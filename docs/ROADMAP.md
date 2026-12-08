# AXON roadmap

Status: current plan, 2026-12-04. It replaces the roadmap of 2026-11-26 (F0-F3), kept in the git history.

Direction: governed memory for coding agents. Identity separation enforced at capture and closed by default; offline traceability from a line to its commit to the agent session, with no transcript sent to a remote; a record of what enters the context, with retention, forget and export. These are planned, not built yet.

What already works, what is missing, how each piece is tested and the five gates of "reliable enough" are in [RELIABILITY.md](RELIABILITY.md).

Every item goes through a reviewed plan before it is built. No date is promised. Open work is tracked in GitHub issues as items enter execution.

## Slices, in order

The work is cut into slices. Each slice makes one flow work end to end, and they are built in this order.

1. Slice 0: the yardstick - how to measure the tokens injected into an agent's context and retrieval accuracy.
2. Slice 1: one agent writes, the server restarts, another agent recovers it with its origin; backup and restore.
3. Slice 2: one search across decisions, lessons, session notes and conversations.
4. Slice 3: `axon_get_context` takes the task and returns a context pack within a token budget.
5. Slice 4: governance - identity that holds, a record of what was delivered to the agent, forget and export.
6. Slice 5: automatic capture of the workflows of an agent host.
7. Slice 6: consolidate, replace and expire memories.
8. Slice 7: benchmark, and the decision on what AXON takes over from an existing agent memory.

## Done

Merged on `master`:

- F0.1: `axon hooks install --apply` in pre-commit repos installs the drivers and registers the repo, or fails (#238).
- F0.2: the spool refuses to write when git could stage the payload (#241).
- F0.3: one `session_memory` row per session (#242).
- F0.4: capture and writes require an explicit identity (#244).
- F0.4b: git hooks, notes, ADRs and MCP writes honour the restricted tree (#250).
- F0.5: repo hygiene - only current measured claims, one roadmap (#237).
- F0.5b: setup starts only Postgres, no Ollama services (#240).
- F1.1a: storage protocols and `open_store`, schema in migrations (#251).

## Proposed changes to the earlier items

These are proposals, not decisions; each one comes back as its own decision before it changes work already approved.

| Item | Proposed |
| --- | --- |
| F1.1c (storage import and cutover commands), F1.1d (SQLite becomes the default) and the test fixture rebuild | moved to slice 3 |
| F2.1 (identity policy file), F2.2 (injection log and `axon audit`), F2.3 (retention, forget and export) | in slice 4 (automatic retention in slice 6) |
| F2.4 (`axon why` per line) | deferred |
| F2.5 (compaction rescue) | deferred; revisited in slice 5 |
| F1.4 (optional local semantic search) | deferred |
| F3.2 (launch with measured numbers), F3.3 (updated self-assessment) | deferred |
| F2.6 (classifier) | stays paused |
| F3.1 (open coding-memory benchmark) | becomes slice 7, internal version first |
| I-01 (validity and conflict) and I-03 (consolidation), both in slice 6 | built before slice 4, as phases 1 and 2 of [RELIABILITY.md](RELIABILITY.md); the slice list above is unchanged |

## Storage, platforms and packaging

- Storage today is a single Postgres instance. Embedded SQLite as the default store (F1.1b) is the goal: built after the slice 1 storage change (a storage contract that records which agent wrote each memory, with migration of existing records) and validated before any PyPI release.
- Native Windows (F1.2) is deferred, not removed.
- One-command install from PyPI (F1.3, v0.2) is deferred.
- `axon-context-mcp` 0.1.1 stays on PyPI until the new version is released; it predates the current design and should not be used. Install from source.
