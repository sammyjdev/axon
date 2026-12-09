from __future__ import annotations

import asyncio
import hashlib
import inspect
import logging
import os
import time
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from functools import wraps
from typing import Any, Literal

from axon import identity
from axon.identity import Containment
from axon.observability.trace_store import TracePayload, TraceRecorder, TraceStore

logger = logging.getLogger(__name__)

RiskClass = Literal["read", "write", "destructive"]

# Args whose values are safe to log verbatim (low cardinality, no PII).
_ARG_VALUE_ALLOWLIST: frozenset[str] = frozenset(
    {
        "risk",
        "caller",
        "agent",
        "repo",
        "ctx",
        "event_type",
        "depth",
        "language",
        "max_depth",
        "max_nodes",
        "max_tokens",
        "top_k",
        "token_budget",
        "rtk_max_tokens",
        "to_agent",
        "project",
        "symbol",
    }
)

_MAX_PAYLOAD_KEYS = 16

#: Fase 4 (crit 19): every tool call is bounded by this many seconds when it is set.
TOOL_TIMEOUT_ENV = "AXON_TOOL_TIMEOUT_S"


class ToolTimeout(Exception):
    """A tool call ran past `AXON_TOOL_TIMEOUT_S` or the statement timeout."""

    code = "timeout"

    def __init__(self) -> None:
        super().__init__("timeout")


def tool_timeout_s() -> float | None:
    raw = os.environ.get(TOOL_TIMEOUT_ENV, "").strip()
    if not raw:
        return None
    value = float(raw)
    if value <= 0:
        raise ValueError(f"{TOOL_TIMEOUT_ENV} must be a positive number of seconds")
    return value


def error_code(exc: BaseException) -> str:
    """The closed code of a failure, for the trace (crit 18): never the message, which can
    hold the caller's text."""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and code.replace("_", "").isalnum() and len(code) <= 40:
        return code
    if isinstance(exc, TimeoutError) or getattr(exc, "sqlstate", None) == "57014":
        return "timeout"
    if getattr(exc, "sqlstate", None):
        return f"sqlstate_{exc.sqlstate}"
    return "error"


def _resolve_failure_store():
    """The FailureStore for tool failures, or None when Postgres is not
    configured. Indirection kept so tests can substitute a sink - and so a
    missing DSN degrades to "no diagnostics" rather than an import error."""
    from axon.store import process_store

    store = process_store()
    return store.failures if store.dsn else None


async def _record_tool_failure(*, tool_name: str, ctx: str, exc: Exception) -> None:
    """Best effort by construction: recording a failure must never become a
    second failure. Any error here is swallowed so the caller still sees the
    exception that actually happened."""
    try:
        store = _resolve_failure_store()
        if store is None:
            return
        from axon.store.failure_store import FailureRecord

        # The store migrates before its first connection, so the table is there even on
        # a database nothing else has opened yet.
        await store.save_failure(
            FailureRecord(
                project="axon",
                operation=tool_name,
                error_message=str(exc)[:500],
                probable_cause=type(exc).__name__,
                tags=["mcp-tool", f"ctx:{ctx}"],
            )
        )
    except Exception:  # noqa: BLE001 - diagnostics never mask the real error
        logger.debug("failure_record write failed for %s", tool_name, exc_info=True)

_CURRENT_RECORDER: ContextVar[TraceRecorder | None] = ContextVar(
    "axon_current_trace_recorder", default=None
)


def current_trace_recorder() -> TraceRecorder | None:
    return _CURRENT_RECORDER.get()


def _sha8(value: str) -> str:
    # a path from a client may hold a lone surrogate: hashing it must not fail
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()[:8]


def _summarize_args(bound: inspect.BoundArguments) -> TracePayload:
    payload: TracePayload = {}
    truncated = False
    items = list(bound.arguments.items())
    for idx, (name, value) in enumerate(items):
        if len(payload) >= _MAX_PAYLOAD_KEYS - 1:
            # leave room for the _truncated marker and stop iterating;
            # accounting for remaining args being silently dropped.
            if idx < len(items):
                truncated = True
            break
        if value is None:
            payload[name] = None
            continue
        if isinstance(value, bool) or isinstance(value, int | float):
            payload[name] = value
            continue
        if isinstance(value, str):
            if name in _ARG_VALUE_ALLOWLIST:
                payload[name] = value
            else:
                payload[f"{name}_len"] = len(value)
                payload[f"{name}_sha8"] = _sha8(value)
            continue
        if isinstance(value, list | tuple | set):
            payload[f"{name}_len"] = len(value)
            continue
        if isinstance(value, dict):
            payload[f"{name}_len"] = len(value)
            continue
        # fallback: only record type
        payload[f"{name}_type"] = type(value).__name__
    if truncated:
        payload["_truncated"] = True
    return payload


def _bind(
    sig: inspect.Signature, args: tuple, kwargs: dict
) -> inspect.BoundArguments | None:
    """The call's arguments with defaults applied.

    None if bind_partial rejects the call (e.g. unexpected kwarg): the wrapped
    function will raise the real TypeError when the caller forwards the args.
    """
    try:
        bound = sig.bind_partial(*args, **kwargs)
        bound.apply_defaults()
    except TypeError:
        return None
    return bound


def _process_arguments(bound: inspect.BoundArguments | None) -> tuple[TracePayload, Any]:
    """Summarize the bound args and extract the ctx value.

    Returns (arg_payload, raw_ctx_value). Raw ctx is returned unprocessed
    so the caller can run its own coercion / warning.
    """
    if bound is None:
        return {}, None
    return _summarize_args(bound), bound.arguments.get("ctx")


def _redact_locations(payload: TracePayload) -> TracePayload:
    """The payload of a call that is not shown to be outside the restricted tree:
    no repo, no project and no value that looks like a path."""
    redacted: TracePayload = {}
    for name, value in payload.items():
        if isinstance(value, str) and name in _ARG_VALUE_ALLOWLIST and (
            name in ("repo", "project") or "/" in value
        ):
            redacted[f"{name}_len"] = len(value)
            redacted[f"{name}_sha8"] = _sha8(value)
        else:
            redacted[name] = value
    return redacted


def _worst(*verdicts: Containment) -> Containment:
    for verdict in (Containment.IN, Containment.UNCLEAR):
        if verdict in verdicts:
            return verdict
    return Containment.OUT


def _place_verdict(place: str) -> Containment:
    """A place writes come from: in the tree, or holding the tree inside it."""
    return _worst(identity.workspace_verdict(place), identity.contains_restricted_root(place))


def _repo_verdicts(bound: inspect.BoundArguments | None, bases: list[str]) -> list[Containment]:
    """Each path-like `repo` the call names, read as `_resolve_repo` reads it."""
    from axon.mcp.server import _repo_place

    arguments = bound.arguments if bound is not None else {}
    values = [arguments.get("repo")]
    payload = arguments.get("payload")
    if isinstance(payload, dict):
        values.append(payload.get("repo"))
    verdicts = []
    for value in values:
        place = _repo_place(value)
        if place is not None:
            verdicts += [identity.workspace_verdict(place, base=base) for base in bases]
    return verdicts


def mcp_write_verdict(bound: inspect.BoundArguments | None) -> Containment:
    """Where a write call runs: the worst of the session root, the process cwd and
    each path-like `repo`. What cannot be proven is `UNCLEAR`. Never raises."""
    try:
        if identity.named_restricted_root() is None:
            return Containment.OUT
        from axon.mcp import server

        bases: list[str] = []
        verdicts: list[Containment] = []
        session = server._SESSION_ROOT
        if session is not None and os.path.isabs(session) and os.path.isdir(session):
            verdicts.append(_place_verdict(session))
            if verdicts[-1] is not Containment.UNCLEAR:
                bases.append(session)
        else:
            verdicts.append(Containment.UNCLEAR)
        try:
            cwd = os.getcwd()
        except OSError:
            verdicts.append(Containment.UNCLEAR)
        else:
            verdicts.append(_place_verdict(cwd))
            bases.append(cwd)
        return _worst(*verdicts, *_repo_verdicts(bound, bases))
    except Exception:  # unproven is restricted
        return Containment.UNCLEAR


def _estimate_tokens(result: Any) -> int:
    if result is None:
        return 0
    if isinstance(result, str):
        return len(result) // 4
    try:
        return len(str(result)) // 4
    except Exception:
        return 0


def _coerce_ctx(value: Any, *, tool_name: str) -> str | None:
    if value is None or isinstance(value, str):
        return value
    coerced = str(value)
    logger.warning(
        "non-string ctx %r in %s coerced to %r — pass an explicit string ctx",
        type(value).__name__,
        tool_name,
        coerced,
    )
    return coerced


def _resolve_store(store: TraceStore | None) -> TraceStore:
    if store is not None:
        return store
    # Imported lazily to avoid a circular import at module load time.
    from axon.mcp import server as _server

    return _server._TRACE_STORE


def _resolve_policy():
    from axon.policy.core import PolicyRegistry

    # New instance each call to honour any test-level env mutation
    # (e.g. AXON_ALLOW_DESTRUCTIVE) without state caching.
    return PolicyRegistry()


def traced_tool(
    *,
    risk: RiskClass,
    name: str | None = None,
    store: TraceStore | None = None,
    touches_items: bool = True,
) -> Callable[[Callable[..., Awaitable[Any]]], Callable[..., Awaitable[Any]]]:
    def decorator(
        fn: Callable[..., Awaitable[Any]],
    ) -> Callable[..., Awaitable[Any]]:
        tool_name = name or fn.__name__
        sig = inspect.signature(fn)

        @wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            trace_store = _resolve_store(store)
            trace_id = uuid.uuid4().hex
            bound = _bind(sig, args, kwargs)
            arg_payload, raw_ctx = _process_arguments(bound)
            ctx_str = _coerce_ctx(raw_ctx, tool_name=tool_name)

            recorder = trace_store.recorder(
                trace_id=trace_id,
                caller=f"mcp.{tool_name}",
                ctx=ctx_str,
            )

            # before the first record: a call in the tree leaves no path in it
            tree = mcp_write_verdict(bound) if risk != "read" else Containment.OUT
            if tree is not Containment.OUT:
                arg_payload = _redact_locations(arg_payload)

            invoke_payload: TracePayload = {"risk": risk}
            invoke_payload.update(arg_payload)
            recorder.append_stage("invoke", payload=invoke_payload)

            policy_decision = None
            if risk != "read":
                policy = _resolve_policy()
                policy_decision = policy.decide_tool_action(
                    risk=risk, ctx=ctx_str, tree=tree
                )
                recorder.append_policy_decision(policy_decision)
                if not policy_decision.allowed:
                    from axon.policy.core import PolicyDenied, ReasonCode

                    if policy_decision.reason_code is ReasonCode.DENY_RESTRICTED_TREE_WRITE:
                        from axon.store.privacy_skips import record_privacy_skip

                        record_privacy_skip(
                            "mcp_write", "denied" if tree is Containment.IN else "unclear"
                        )

                    exc = PolicyDenied(policy_decision)
                    recorder.append_stage(
                        "error",
                        payload={
                            "ok": False,
                            "latency_ms": 0,
                            "error_type": "PolicyDenied",
                            "error_code": "policy_denied",
                            "reason_code": policy_decision.reason_code.value,
                        },
                    )
                    raise exc

            if touches_items:
                from axon.provenance import ScopeRefused, read_partition, require_scope

                # before any store opens: no scope, no write, and no row for the refusal;
                # a read needs the partition only, a write also the declared origin
                try:
                    require_scope() if risk in ("write", "destructive") else read_partition()
                except ScopeRefused as refused:
                    recorder.append_stage(
                        "error",
                        payload={
                            "ok": False,
                            "latency_ms": 0,
                            "error_type": "ScopeRefused",
                            "error_code": refused.code,
                            "reason_code": refused.code,
                        },
                    )
                    raise

            token = _CURRENT_RECORDER.set(recorder)
            start = time.perf_counter()
            try:
                limit = tool_timeout_s()
                if limit is None:
                    result = await fn(*args, **kwargs)
                else:
                    try:
                        result = await asyncio.wait_for(fn(*args, **kwargs), limit)
                    except TimeoutError:
                        raise ToolTimeout() from None
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                latency_ms = int((time.perf_counter() - start) * 1000)
                recorder.append_stage(
                    "error",
                    payload={
                        "ok": False,
                        "latency_ms": latency_ms,
                        # a coded error names the failure it stands for
                        "error_type": getattr(exc, "origin_type", None) or type(exc).__name__,
                        "error_code": error_code(exc),
                    },
                )
                from axon.provenance import ScopeRefused

                # a refusal of the partition or the origin writes no row, not even this one
                if not isinstance(exc, ScopeRefused):
                    await _record_tool_failure(tool_name=tool_name, ctx=ctx_str, exc=exc)
                raise
            else:
                latency_ms = int((time.perf_counter() - start) * 1000)
                recorder.append_stage(
                    "output",
                    payload={
                        "ok": True,
                        "latency_ms": latency_ms,
                        "output_tokens": _estimate_tokens(result),
                    },
                )
                return result
            finally:
                _CURRENT_RECORDER.reset(token)

        return wrapper

    return decorator
