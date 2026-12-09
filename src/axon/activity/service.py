import json
import logging
from collections.abc import AsyncIterator, Iterable, Sequence
from dataclasses import dataclass

from axon import provenance
from axon.activity.export import event_to_jsonl_line, jsonl_line_to_event
from axon.activity.models import (
    ActivityEvent,
    ActivityFilters,
    ActivityPage,
    ActivitySession,
    SourceCursor,
)
from axon.activity.spool import activity_spool_paths, drain_spool, spool_event
from axon.identity import IdentityMissingError, require_identity
from axon.store.pg_errors import activity_error_is_retryable
from axon.store.protocols import ActivityRepository

logger = logging.getLogger(__name__)

@dataclass
class IngestResult:
    spooled: int
    stored: int
    warnings: list[str]

@dataclass
class HealthReport:
    pending_count: int
    pending_bytes: int
    stored_bytes: int | None
    latest_error: str | None
    compatibility_warnings: list[str]
    #: What measured `stored_bytes`. Not part of what the CLI and the HTTP API print.
    size_source: str | None = None

    @property
    def size_bytes(self) -> int | None:
        return self.stored_bytes

class ActivityService:
    def __init__(self, repo: ActivityRepository) -> None:
        self.repo = repo

    async def ingest_events(
        self,
        events: Sequence[ActivityEvent],
        *,
        cursor: SourceCursor,
        byte_offset: int = 0,
        sessions: Sequence[ActivitySession] = (),
    ) -> IngestResult:
        """Spool sessions and events durably, then drain the shared spool.

        The spool directory is shared by every caller of this method (one
        process-wide pending queue), so a drain triggered by THIS call can
        sweep up items a different, earlier call spooled and never finished
        draining (e.g. after a transient DB outage). Each spooled item
        therefore carries its OWN cursor/byte_offset (embedded at spool
        time), never the enclosing call's `cursor`/`byte_offset` closed over
        by the sink - otherwise a leftover item from another source would be
        replayed under the wrong (harness, source_id) cursor identity, or
        this call's cursor would be stamped onto an unrelated source.
        """
        scope = provenance.require_scope(projects=tuple(s.project for s in sessions))
        require_identity()
        spooled = 0
        warnings: list[str] = []
        cursor_payload = cursor.model_dump(mode="json")
        # each spooled item carries the partition and the origin it was written under
        stamped = provenance.scope_payload(scope)

        for session in sessions:
            await spool_event(
                {"item_type": "session", "data": session.model_dump(mode="json"),
                 "scope": stamped},
                commit_hash=f"session-{session.harness}-{session.session_id}",
            )
            spooled += 1

        for event in events:
            await spool_event(
                {
                    "item_type": "event",
                    "cursor": cursor_payload,
                    "byte_offset": byte_offset,
                    "data": event.model_dump(mode="json"),
                    "scope": stamped,
                },
                commit_hash=event.event_id,
            )
            spooled += 1

        def is_retryable(e: Exception) -> bool:
            if isinstance(e, IdentityMissingError):
                return True
            return activity_error_is_retryable(e)

        async def sink(payload: dict) -> None:
            # a payload without a partition and an origin, or of another partition,
            # is quarantined, never stored (Fase 3, criterion 9)
            with provenance.replaying(provenance.scope_from_payload(payload)):
                await _store(payload)

        async def _store(payload: dict) -> None:
            if payload.get("item_type") == "session":
                session_obj = ActivitySession.model_validate(payload["data"])
                await self.repo.upsert_session(session_obj)
                return
            ev = ActivityEvent.model_validate(payload["data"])
            item_cursor = SourceCursor.model_validate(payload["cursor"])
            item_byte_offset = payload["byte_offset"]
            await self.repo.replay_spooled_event(ev, item_cursor, byte_offset=item_byte_offset)

        res = await drain_spool(
            None,
            sink=sink,
            is_retryable=is_retryable
        )

        stored = res.processed
        if res.quarantined:
            warnings.append(f"{res.quarantined} events were quarantined during drain.")

        return IngestResult(spooled=spooled, stored=stored, warnings=warnings)

    async def get_session_timeline(self, session_id: str) -> list[ActivityEvent]:
        return await self.repo.list_session_events(session_id)

    async def search_activity(
        self, query: str, *, filters: ActivityFilters, limit: int, cursor: str | None
    ) -> ActivityPage:
        offset = int(cursor) if cursor else 0
        events = await self.repo.search_events(
            query, filters=filters, limit=limit + 1, offset=offset
        )

        next_cursor = None
        if len(events) > limit:
            events = events[:limit]
            next_cursor = str(offset + limit)
            
        return ActivityPage(events=events, next_cursor=next_cursor)

    async def export_activity(self, session_id: str) -> AsyncIterator[str]:
        session = await self.repo.get_session(session_id)
        workspace = session.get("workspace") if session else None
        for event in await self.repo.list_session_events(session_id):
            yield event_to_jsonl_line(event, workspace=workspace)

    async def import_events(self, lines: Iterable[str]) -> IngestResult:
        stored = 0
        spooled = 0
        warnings = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            event = jsonl_line_to_event(line)
            await self.repo.upsert_event(event)
            stored += 1
        return IngestResult(spooled=spooled, stored=stored, warnings=warnings)

    async def health(self) -> HealthReport:
        paths = activity_spool_paths()
        pending_count = 0
        pending_bytes = 0
        if paths.pending_dir.exists():
            for f in paths.pending_dir.iterdir():
                if f.is_file():
                    pending_count += 1
                    pending_bytes += f.stat().st_size
                    
        latest_error = None
        if paths.quarantine_log.exists():
            try:
                # Read the last line for the latest error
                lines = paths.quarantine_log.read_text().splitlines()
                if lines:
                    last_line = json.loads(lines[-1])
                    latest_error = last_line.get("reason")
            except Exception as e:
                logger.warning("Could not read quarantine log: %s", e)
                
        stored_bytes = None
        size_source = None
        try:
            stored_bytes, size_source = await self.repo.activity_size_bytes()
        except Exception as e:
            logger.warning("Could not query stored_bytes: %s", e)
            
        return HealthReport(
            pending_count=pending_count,
            pending_bytes=pending_bytes,
            stored_bytes=stored_bytes,
            latest_error=latest_error,
            compatibility_warnings=[],
            size_source=size_source,
        )
