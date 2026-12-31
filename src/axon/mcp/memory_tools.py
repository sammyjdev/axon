"""The `memory` tool profile of `axon serve` (Fase 4, S4, crit 14-17): exactly four tools.

- `axon_recall(query, limit=5)`: memories of `openbot-<AXON_AGENT>` sharing a word, and
  of `openbot-<name>` for each name of `AXON_READ_ALSO`; each line names its owner.
- `axon_remember(text)`: store one memory, once per folded text.
- `axon_forget(id)`: delete one memory of the project and partition.
- `axon_health()`: Postgres and the vault, as codes only: no message, no path.

A failure is an error whose text is one closed code (`empty_text`, `not_found`,
`schema_behind`, `partition_missing`, `timeout`, `unknown_tool`, ...): no message of the
store, the database or the caller's text reaches the client or the log.

The read scope (chain 20261216-axon-uso-3-agentes, crit 1-4) comes only from the
environment of the process: `AXON_AGENT` and `AXON_READ_ALSO`, a comma list of agent
names. No tool takes an agent, a project or a scope; `axon_remember` and `axon_forget`
act only on `openbot-<AXON_AGENT>`. A name that is not an agent name fails `axon_recall`
with `invalid_read_scope` before any read.
"""

from __future__ import annotations

import asyncio
import os
import re
from datetime import UTC, datetime
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from axon.mcp import server as full
from axon.observability.traced_tool import current_trace_recorder, error_code, traced_tool

MEMORY_TOOLS = ("axon_recall", "axon_remember", "axon_forget", "axon_health")
RECALL_MAX = 20
READ_ALSO_ENV = "AXON_READ_ALSO"
_AGENT_NAME = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class CodedToolError(ToolError):
    """A tool failure whose text is its closed code."""

    def __init__(self, code: str, origin_type: str | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.origin_type = origin_type


class MemoryServer(MCPServer):
    """An MCP server whose unknown tool and every tool failure are one closed code."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> Any:
        from pydantic import ValidationError

        if name not in MEMORY_TOOLS:
            raise CodedToolError("unknown_tool")
        try:
            return await super().call_tool(name, arguments, context)
        except CodedToolError:
            raise
        except ToolError as exc:
            cause = exc.__cause__
            if not isinstance(exc, UnexpectedToolError) and isinstance(cause, ValidationError):
                raise CodedToolError("invalid_arguments") from None
            if isinstance(cause, CodedToolError):
                raise CodedToolError(cause.code) from None
            if cause is not None:
                raise CodedToolError(error_code(cause)) from None
            raise CodedToolError("error") from None


mcp = MemoryServer("axon-memory", lifespan=full.store_lifespan)


def _project() -> str:
    from axon.provenance import require_scope
    from axon.store.memory import project_of

    return project_of(require_scope().agent)


def _read_also() -> list[str]:
    """The names of `AXON_READ_ALSO`, checked before any read: absent or empty is none."""
    raw = os.environ.get(READ_ALSO_ENV, "")
    if not raw:
        return []
    names = raw.split(",")
    if not all(_AGENT_NAME.fullmatch(name) for name in names):
        raise CodedToolError("invalid_read_scope")
    return names


def _read_projects(own: str, names: list[str]) -> list[str]:
    """`own` first, then the project of each name; each project once."""
    from axon.store.memory import project_of

    projects = [own]
    for name in names:
        project = project_of(name)
        if project not in projects:
            projects.append(project)
    return projects


def _store():
    from axon.store import process_store

    return process_store().memory


def _result(ids: list[str]) -> None:
    trace = current_trace_recorder()
    if trace is not None:
        trace.append_stage("result", payload={"ids": ",".join(ids), "count": len(ids)})


def _fail(exc: Exception) -> ToolError:
    return CodedToolError(error_code(exc), type(exc).__name__)


@mcp.tool()
@traced_tool(risk="read", name="axon_recall")
async def axon_recall(query: str, limit: int = 5) -> str:
    """Memories that share a word with the query, one per line:
    `- <id> (<YYYY-MM-DD>): [owner: <agent>] <text>`, where <agent> is the agent that owns
    the memory."""
    from axon.store.memory import rank, recall_lines

    if not 1 <= limit <= RECALL_MAX:
        raise CodedToolError("invalid_limit")
    names = _read_also()
    try:
        store = _store()
        by_project = {p: await store.all_of(p) for p in _read_projects(_project(), names)}
    except Exception as exc:  # noqa: BLE001 - a closed code, never the message
        raise _fail(exc) from None
    everything = [m for memories in by_project.values() for m in memories]
    found = rank(everything, query, limit)
    _result([m.id for m in found])
    if not found:
        return "no memories matching"
    return "\n".join(recall_lines(found, by_project, datetime.now(UTC)))


@mcp.tool()
@traced_tool(risk="write", name="axon_remember")
async def axon_remember(text: str) -> str:
    """Store a durable fact as one memory, whole, up to 2000 characters. Returns
    `remembered <id>`, or `already remembered <id>` when the same text is stored.
    `secret_detected`: the text holds a password, token or key; nothing was stored; write the
    fact again without the value. `text_too_long`: the text is longer than the limit
    (2000 unless set lower); nothing was stored; split it into shorter memories."""
    try:
        stored, memory_id = await _store().remember(_project(), text)
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from None
    _result([memory_id])
    return f"remembered {memory_id}" if stored else f"already remembered {memory_id}"


@mcp.tool()
@traced_tool(risk="write", name="axon_forget")
async def axon_forget(id: str) -> str:  # noqa: A002 - the contract's argument name
    """Delete one of your memories by id. Returns `forgotten <id>`."""
    try:
        await _store().forget(_project(), id)
    except Exception as exc:  # noqa: BLE001
        raise _fail(exc) from None
    _result([id])
    return f"forgotten {id}"


# reads no item: it probes Postgres and looks for the vault, so it runs without a partition
@mcp.tool(name="axon_health")
@traced_tool(risk="read", touches_items=False, name="axon_health")
async def axon_health() -> str:
    """Report the health of AXON: Postgres and the vault. Codes only (Rita F4): the full
    server's probe text can hold a database message or the vault path."""
    lines = ["# AXON health"]
    try:
        await asyncio.wait_for(full._probe_postgres(), timeout=2.0)  # noqa: SLF001
        lines.append("- postgres: ok")
    except Exception as exc:  # noqa: BLE001 - reported as a closed code
        lines.append(f"- postgres: down ({error_code(exc)})")
    lines.append("- vault: found" if full.discover_vault() else "- vault: not found")
    return "\n".join(lines)
