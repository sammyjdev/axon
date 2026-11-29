from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from axon.config.runtime import RuntimeConfig, is_corporate_context, load_runtime_config
from axon.identity import Containment, IdentityMissingError, require_identity
from axon.observability.compliance import ComplianceEvent, emit_compliance_event
from axon.observability.trace_store import TracePayload, TraceStore

_TRUTHY = frozenset({"1", "true", "yes", "on"})


def _env_truthy(name: str) -> bool:
    value = os.getenv(name)
    if value is None:
        return False
    return value.strip().lower() in _TRUTHY


class SensitivityLevel(StrEnum):
    PUBLIC = "PUBLIC"
    CONFIDENTIAL = "CONFIDENTIAL"
    RESTRICTED = "RESTRICTED"


class RouteType(StrEnum):
    LOCAL = "local"
    CLOUD = "cloud"


class ReasonCode(StrEnum):
    ALLOW_PUBLIC = "ALLOW_PUBLIC"
    ALLOW_LOCAL = "ALLOW_LOCAL"
    DENY_CORPORATE_CLOUD = "DENY_CORPORATE_CLOUD"
    DENY_FORCE_CLOUD = "DENY_FORCE_CLOUD"
    DENY_RESTRICTED_CLOUD = "DENY_RESTRICTED_CLOUD"
    DENY_CONFIDENTIAL_CLOUD = "DENY_CONFIDENTIAL_CLOUD"
    DENY_BUDGET_PRE_SEND = "DENY_BUDGET_PRE_SEND"
    DENY_BREAKER_OPEN = "DENY_BREAKER_OPEN"
    DENY_RATE_LIMIT = "DENY_RATE_LIMIT"
    DENY_DESTRUCTIVE_NO_CONSENT = "DENY_DESTRUCTIVE_NO_CONSENT"
    DENY_RESTRICTED_TOOL_WRITE = "DENY_RESTRICTED_TOOL_WRITE"
    DENY_IDENTITY_MISSING = "DENY_IDENTITY_MISSING"
    DENY_RESTRICTED_TREE_WRITE = "DENY_RESTRICTED_TREE_WRITE"


class PolicyDenied(Exception):
    def __init__(self, decision: PolicyDecision) -> None:
        super().__init__(
            decision.message
            or f"policy denied tool action: {decision.reason_code.value}"
        )
        self.decision = decision


@dataclass(frozen=True)
class PolicyDecision:
    decision_id: str
    allowed: bool
    reason_code: ReasonCode
    policy_version: str
    route: RouteType
    model: str
    ctx: str | None
    sensitivity: SensitivityLevel
    metadata: dict[str, str] = field(default_factory=dict)
    #: What PolicyDenied says instead of the reason code.
    message: str = ""


class PolicyRegistry:
    def __init__(self, runtime: RuntimeConfig | None = None) -> None:
        self._runtime = runtime or load_runtime_config()

    @property
    def policy_version(self) -> str:
        return self._runtime.policy_version

    def decide(
        self,
        *,
        ctx: str | None,
        model: str,
        caller: str | None = None,
        force_cloud: bool = False,
        sensitivity: SensitivityLevel | None = None,
        trace_store: TraceStore | None = None,
        trace_id: str | None = None,
        trace_payload: TracePayload | None = None,
    ) -> PolicyDecision:
        route = RouteType.LOCAL if model.startswith("ollama/") else RouteType.CLOUD
        effective_sensitivity = sensitivity or self._sensitivity_from_ctx(ctx)
        decision_id = str(uuid.uuid4())

        if route is RouteType.LOCAL:
            decision = PolicyDecision(
                decision_id=decision_id,
                allowed=True,
                reason_code=ReasonCode.ALLOW_LOCAL,
                policy_version=self.policy_version,
                route=route,
                model=model,
                ctx=ctx,
                sensitivity=effective_sensitivity,
            )
            self._emit(
                decision,
                caller,
                trace_store=trace_store,
                trace_id=trace_id,
                trace_payload=trace_payload,
            )
            return decision

        if force_cloud and is_corporate_context(ctx):
            decision = PolicyDecision(
                decision_id=decision_id,
                allowed=False,
                reason_code=ReasonCode.DENY_FORCE_CLOUD,
                policy_version=self.policy_version,
                route=route,
                model=model,
                ctx=ctx,
                sensitivity=effective_sensitivity,
            )
            self._emit(
                decision,
                caller,
                trace_store=trace_store,
                trace_id=trace_id,
                trace_payload=trace_payload,
            )
            return decision

        if is_corporate_context(ctx):
            decision = PolicyDecision(
                decision_id=decision_id,
                allowed=False,
                reason_code=ReasonCode.DENY_CORPORATE_CLOUD,
                policy_version=self.policy_version,
                route=route,
                model=model,
                ctx=ctx,
                sensitivity=effective_sensitivity,
            )
            self._emit(
                decision,
                caller,
                trace_store=trace_store,
                trace_id=trace_id,
                trace_payload=trace_payload,
            )
            return decision

        if effective_sensitivity is SensitivityLevel.RESTRICTED:
            decision = PolicyDecision(
                decision_id=decision_id,
                allowed=False,
                reason_code=ReasonCode.DENY_RESTRICTED_CLOUD,
                policy_version=self.policy_version,
                route=route,
                model=model,
                ctx=ctx,
                sensitivity=effective_sensitivity,
            )
            self._emit(
                decision,
                caller,
                trace_store=trace_store,
                trace_id=trace_id,
                trace_payload=trace_payload,
            )
            return decision

        if effective_sensitivity is SensitivityLevel.CONFIDENTIAL:
            decision = PolicyDecision(
                decision_id=decision_id,
                allowed=False,
                reason_code=ReasonCode.DENY_CONFIDENTIAL_CLOUD,
                policy_version=self.policy_version,
                route=route,
                model=model,
                ctx=ctx,
                sensitivity=effective_sensitivity,
            )
            self._emit(
                decision,
                caller,
                trace_store=trace_store,
                trace_id=trace_id,
                trace_payload=trace_payload,
            )
            return decision

        decision = PolicyDecision(
            decision_id=decision_id,
            allowed=True,
            reason_code=ReasonCode.ALLOW_PUBLIC,
            policy_version=self.policy_version,
            route=route,
            model=model,
            ctx=ctx,
            sensitivity=effective_sensitivity,
        )
        self._emit(
            decision,
            caller,
            trace_store=trace_store,
            trace_id=trace_id,
            trace_payload=trace_payload,
        )
        return decision

    def decide_tool_action(
        self,
        *,
        risk: Literal["read", "write", "destructive"],
        ctx: str | None = None,
        tree: Containment = Containment.OUT,
    ) -> PolicyDecision:
        """`tree` is where the call runs; anything but `OUT` denies a write."""
        sensitivity = self._sensitivity_from_ctx(ctx)

        def _build(
            allowed: bool, reason: ReasonCode, *, message: str = "", **extra: str
        ) -> PolicyDecision:
            return PolicyDecision(
                decision_id=str(uuid.uuid4()),
                allowed=allowed,
                reason_code=reason,
                policy_version=self.policy_version,
                route=RouteType.LOCAL,
                model="",
                ctx=ctx,
                sensitivity=sensitivity,
                metadata={"risk": risk, **extra},
                message=message,
            )

        refused = None
        if (
            risk in ("write", "destructive")
            and sensitivity is not SensitivityLevel.RESTRICTED
        ):
            try:
                require_identity()
            except IdentityMissingError as exc:
                refused = exc

        if (
            risk in ("write", "destructive")
            and sensitivity is SensitivityLevel.RESTRICTED
        ):
            decision = _build(False, ReasonCode.DENY_RESTRICTED_TOOL_WRITE)
        elif refused is not None:
            decision = _build(
                False,
                ReasonCode.DENY_IDENTITY_MISSING,
                message=str(refused),
                identity_code=refused.code,
            )
        elif risk in ("write", "destructive") and tree is not Containment.OUT:
            decision = _build(
                False,
                ReasonCode.DENY_RESTRICTED_TREE_WRITE,
                restricted="tree" if tree is Containment.IN else "unproven",
            )
        elif risk == "destructive" and not _env_truthy("AXON_ALLOW_DESTRUCTIVE"):
            decision = _build(False, ReasonCode.DENY_DESTRUCTIVE_NO_CONSENT)
        else:
            decision = _build(True, ReasonCode.ALLOW_PUBLIC)

        self._emit(decision, caller=None)
        return decision

    def _emit(
        self,
        decision: PolicyDecision,
        caller: str | None,
        *,
        trace_store: TraceStore | None = None,
        trace_id: str | None = None,
        trace_payload: TracePayload | None = None,
    ) -> None:
        emit_compliance_event(
            ComplianceEvent(
                decision_id=decision.decision_id,
                reason_code=decision.reason_code.value,
                policy_version=decision.policy_version,
                route=decision.route.value,
                model=decision.model,
                caller=caller,
                ctx=decision.ctx,
                allowed=decision.allowed,
            )
        )
        if trace_store is not None and trace_id is not None and caller is not None:
            trace_store.recorder(
                trace_id=trace_id,
                caller=caller,
                ctx=decision.ctx,
            ).append_policy_decision(decision, payload=trace_payload)

    @staticmethod
    def _sensitivity_from_ctx(ctx: str | None) -> SensitivityLevel:
        if is_corporate_context(ctx):
            return SensitivityLevel.RESTRICTED
        return SensitivityLevel.PUBLIC
