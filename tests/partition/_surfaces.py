"""Every surface of AXON, in exactly one table (Fase 3, S3 crit 23).

- READ: returns item text or an aggregate of items; `test_leak.py` calls each one from a
  process of each partition (crit 22). A surface that returns item text is here whatever
  its `risk`.
- WRITE: stores an item; refused without a scope (crit 4).
- NO_ITEM: touches no item; the reason is given.

Names: `<repo>.<method>` for the six repository protocols, `consolidation.<function>`,
`mcp.<tool>`, `http <METHOD> <path>`, `cli.<command path>`.
"""

from __future__ import annotations

READ = {
    # repositories
    "session.get_session_memories", "session.duplicate_session_memories", "session.get_notes",
    "session.get_recent_changes",
    "decision.find_decisions_by_symbol", "decision.find_decision_by_git_hash",
    "decision.find_decisions_by_git_hash", "decision.find_decisions_by_repo",
    "decision.find_injectable", "decision.all_decisions", "decision.latest_decision_ts",
    "decision.validation_stats", "decision.all_projects", "decision.get_adrs",
    "activity.get_evidence_links", "activity.list_sessions", "activity.search_messages",
    "activity.list_session_events", "activity.search_events", "activity.activity_size_bytes",
    "activity.get_session", "activity.session_ids_for_transcript", "activity.list_session_ids",
    "activity.list_tool_events", "activity.find_commit_origins", "activity.last_user_prompts",
    "activity.recent_sessions",
    "lessons.get", "lessons.get_by_source", "lessons.search", "lessons.catalog",
    "failure.get_recent_failures", "failure.find_failures_by_tag",
    "failure.get_repeated_failures",
    "outcome.get_outcomes_for_context", "outcome.find_outcomes_by_tag",
    # consolidation
    "consolidation.view", "consolidation.drifted",
    # MCP
    "mcp.get_session_memory", "mcp.get_adrs", "mcp.axon_search_lessons",
    "mcp.axon_search_conversations", "mcp.axon_get_context", "mcp.axon_search",
    "mcp.axon_validation_stats", "mcp.axon_session_start", "mcp.axon_handoff",
    # HTTP
    "http GET /api/activity/sessions", "http GET /api/activity/sessions/{session_id}/timeline",
    "http GET /api/activity/search", "http GET /api/activity/health",
    # CLI
    "cli.status", "cli.export", "cli.why", "cli.activity export", "cli.activity search",
    "cli.pilot r11",
    "cli.activity show", "cli.adr list", "cli.adr sync", "cli.session duplicates",
    "cli.consolidate view", "cli.consolidate drifted",
}

#: READ surfaces the leak test reaches only through the repository methods it calls.
LEAK_VIA_REPOSITORY = {
    # Fase 4: counts of `memory.MemoryRepository.all_of`, whose WHERE holds the partition
    # (tests/fase4/test_s5_pg.py reads it from two partitions)
    "cli.pilot r11": "memory.all_of",
    # writes Markdown under the vault root read once at import; its reads are
    # `decision.all_projects` and `decision.get_adrs`
    "cli.adr sync": "decision.all_projects, decision.get_adrs",
    # needs a real git commit; its reads are these three
    "cli.why": "activity.find_commit_origins, activity.last_user_prompts,"
               " decision.find_decisions_by_git_hash",
}

WRITE = {
    "session.save_session_memory", "session.save_note", "session.save_code_change",
    "session.save_session", "session.end_session", "session.drain_pending",
    "decision.save_decision", "decision.add_decision", "decision.save_adr",
    "activity.upsert_session", "activity.upsert_event", "activity.replay_spooled_event",
    "activity.record_evidence_link", "activity.ingest_batch", "activity.add_commit_link",
    "lessons.insert", "lessons.update",
    "failure.save_failure", "outcome.save_outcome",
    "consolidation.propose", "consolidation.approve", "consolidation.apply",
    "consolidation.undo",
    # `save_adr` only echoes the caller's title
    "mcp.save_adr", "mcp.axon_session_end", "mcp.axon_capture_event",
    "mcp.axon_record_outcome", "mcp.axon_record_lesson", "mcp.axon_capture",
    "cli.rekey-repo", "cli.note", "cli.session-save", "cli.seed-lessons", "cli.session-hook",
    "cli.compact-hook", "cli.activity run", "cli.activity import", "cli.activity collect",
    "cli.activity backfill", "cli.activity link-commits", "cli.adr add", "cli.pending drain",
    "cli.pending recover", "cli.session note", "cli.session save",
    "cli.consolidate propose", "cli.consolidate approve", "cli.consolidate apply",
    "cli.consolidate undo",
    # sets the partition of legacy rows, with an adoption row
    "cli.partition adopt-legacy",
    # Fase 4: deletes one memory of the process's partition (tests/fase4/test_s4_*)
    "cli.forget",
    # Fase 4: OpenBot memories as decisions of openbot-<agent>, origin import-openbot
    "cli.import openbot-memories",
}

NO_ITEM = {
    "session.init": "creates the schema",
    "session.close": "closes the pool",
    "decision.close": "closes the pool",
    "decision.next_decision_id": "the next free id, global by design: ids are one sequence",
    "activity.close": "closes the pool",
    "activity.get_cursor": "the import cursor of a transcript; activity_cursors holds no item",
    "lessons.init": "creates the table and the 0013 part of the legacy database",
    "lessons.close": "nothing to close",
    "failure.init": "migrates the database",
    "failure.close": "nothing to close",
    "outcome.init": "migrates the database",
    "outcome.close": "nothing to close",
    "consolidation.normalize_text": "a pure function of its argument",
    "consolidation.plan_groups": "a pure function of the items passed in",
    "consolidation.set_hash": "a pure function of its argument",
    "consolidation.representative": "a pure function of the rows passed in",
    "consolidation.gate_scope": "the scope gate itself",
    "consolidation.gate_identity": "the identity gate itself",
    "consolidation.gate_partition": "the repo gate itself",
    "consolidation.connect": "opens a connection",
    "consolidation.last_kind": "the last event kind of an act: no item text",
    "consolidation.init_connection": "connection settings",
    "consolidation.consolidation_transaction": "opens a transaction",
    "mcp.axon_health": "probes Postgres, the vault and git",
    "http GET /health": "liveness, no data",
    "http GET /api/promotion-candidates": "the promotion candidates file, not the store",
    "http GET /api/gain": "the trace store's compression statistics",
    "http GET /api/activity": "the trace store's records, not the item tables",
    "http GET /dashboard": "a static page",
    "http GET /dashboard/promotions": "a static page",
    "cli.install-hooks": "writes git hook files",
    "cli.init": "writes git hook files",
    "cli.hooks install": "writes git hook files, with the partition baked in",
    "cli.hooks status": "reads the hook files",
    "cli.serve": "starts the MCP server; its tools are listed one by one",
    "cli.serve-http": "starts the HTTP server; its routes are listed one by one",
    "cli.health": "probes Postgres, the vault and git",
    "cli.gain": "the trace store's compression statistics",
    "cli.doctor": "the environment, and the age of the latest capture through"
                  " decision.latest_decision_ts (filtered, crit 21); prints no item",
    "cli.bootstrap": "writes .env.local or the identity file",
    "cli.setup": "a configuration wizard",
    "cli.configure": "writes axon.toml",
    "cli.profile list": "reads axon.toml", "cli.profile use": "writes axon.toml",
    "cli.profile show": "reads axon.toml", "cli.profile create": "writes axon.toml",
    "cli.profile export": "reads axon.toml",
    # Fase 4
    "cli.db migrate": "applies migrations and grants; prints versions only",
    "cli.db status": "versions and grants of the database; prints no item",
    "cli.db way-back": "drops a function, triggers and bookkeeping rows; counts only",
    "cli.db dump": "a backup of the whole database; prints names, counts and hashes only",
    "cli.db verify-restore": "compares counts and key hashes of a restored copy",
    "cli.openbot export-native": "reads an agent's transcripts, never the store",
}
