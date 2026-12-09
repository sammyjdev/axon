"""The `memory` tool profile of `axon serve` (Fase 4, S4, crit 14-17): exactly four tools.

- `axon_recall(query, limit=5)`: memories of `openbot-<AXON_AGENT>` sharing a word.
- `axon_remember(text)`: store one memory, once per folded text.
- `axon_forget(id)`: delete one memory of the project and partition.
- `axon_health()`: the probe of the full server.

A failure is an error whose text is one closed code (`empty_text`, `not_found`,
`schema_behind`, `partition_missing`, `timeout`, `unknown_tool`, ...): no message of the
store, the database or the caller's text reaches the client or the log.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError

from axon.mcp import server as full
from axon.observability.traced_tool import current_trace_recorder, error_code, traced_tool

MEMORY_TOOLS = ("axon_recall", "axon_remember", "axon_forget", "axon_health")
RECALL_MAX = 20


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
    """Your memories that share a word with the query: `- <id> (<date>): <text>`."""
    from axon.store.memory import rank, recall_lines

    if not 1 <= limit <= RECALL_MAX:
        raise CodedToolError("invalid_limit")
    try:
        project = _project()
        everything = await _store().all_of(project)
    except Exception as exc:  # noqa: BLE001 - a closed code, never the message
        raise _fail(exc) from None
    found = rank(everything, query, limit)
    _result([m.id for m in found])
    if not found:
        return "no memories matching"
    return "\n".join(recall_lines(found, everything, project, datetime.now(UTC)))


@mcp.tool()
@traced_tool(risk="write", name="axon_remember")
async def axon_remember(text: str) -> str:
    """Store a durable fact as one memory. Returns `remembered <id>`, or
    `already remembered <id>` when the same text is stored."""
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


mcp.tool(name="axon_health")(full.axon_health)
