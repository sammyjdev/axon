# F1.1a storage protocols checks

Build: `ruff check src`; `python3 -m compileall -q src`
Run suite: `python3 -m pytest tests/characterization tests/storage tests/activity/test_service_protocol.py tests/mcp/test_server_store_lifecycle.py tests/http/test_serve_http_lifecycle.py tests/store/test_lessons_route.py tests/store/test_digest_keys.py tests/store/test_pg_migrations.py tests/test_docs_storage.py tests/test_ci_no_silent_skips.py tests/test_no_live_database.py tests/test_store_seams.py tests/test_suite_never_writes_to_the_live_store.py tests/config/test_runtime_pg.py tests/config/test_ci_preflight.py tests/observability/test_traced_tool_failure_persists.py -v -rs`
Plan: `.specs/features/f1-1a-protocols/plan.md`

25 checks in 4 slices · 6 one-way doors · 0 open, of which 0 block

Check ids are the plan's local numbers; the bracket gives the criterion's own label. Nothing on this page is run on the builder's machine (plan, Proof route): `Run suite` and `Build` are read from this pull request's CI jobs, and `check_proofs.py` is not run. Red is the tests-only commit of each build step. The run on B (46316840745) had no preflight step: its safety is the disposable runner, and no preflight evidence is claimed for it.

## Checks

### S0 - pin what has no tests

**C1** - `axon activity backfill --dry-run`, `get_axon_config_path()` and the failure and outcome tag filters give the outputs of 096c0ef9 exactly (AC 1) [r4 1]
Proof: run suite | test_dry_run_without_a_database_counts_whole_files PASSED
Proof: run suite | test_axon_config_wins_and_stays_as_written PASSED
Proof: run suite | test_unset_with_axon_toml_present PASSED
Proof: run suite | test_unset_with_only_prometheus_toml_present PASSED
Proof: run suite | test_failures_by_tag PASSED
Proof: run suite | test_outcomes_by_tag PASSED
Red: characterization: green at the base. Deliberate breaks, one per test: the stderr text `counting whole files` -> `counting every file`; `Path(config_env).expanduser()` -> `.absolute()` on it; `not new_path.exists()` -> `new_path.exists()` (one edit, the last two config tests); `_tag_pattern` without the quotes in each store.

### S1 - one boundary, one entry point

**C2** - `asyncpg` and `sqlite3` are imported only under `src/axon/store/`, and `ATTACH` is in no file under `src/` (AC 2) [r4 8]
Proof: run suite | test_db_drivers_only_in_store PASSED
Proof: run suite | test_no_attach PASSED
Red: 4 files import `asyncpg` outside `store/`; `test_no_attach` is a guard, break: a planted `ATTACH` in a scanned copy.

**C3** - `activity/service.py` holds no SQL and no `_ensure_pool`, and `health()` reports `pg_total_relation_size('activity_events')` with its `size_source` (AC 3) [r4 9]
Proof: run suite | test_service_has_no_sql PASSED
Proof: run suite | test_size_bytes_semantics PASSED
Red: SQL and `_ensure_pool` in the service; no `activity_size_bytes`.

**C4** - `open_store` with another identity raises `ValueError("only the 'default' store exists before F2.1")` and creates no file (AC 4) [r4 11]
Proof: run suite | test_only_default_identity PASSED
Red: no `open_store`.

**C5** - 20 MCP calls, or 20 HTTP requests, run the migration runner 1 time and `open_store` 1 time (AC 5) [r4 31]
Proof: run suite | test_one_open_per_process PASSED
Red: one run per call.

**C6** - `_get_db_path` is gone and `resolve_dsn("default")` equals the test's `AXON_PG_URL` (AC 6) [new A1]
Proof: run suite | test_the_outcome_store_follows_the_active_dsn PASSED
Proof: run suite | test_get_db_path_is_gone PASSED
Red: `_get_db_path` in `pb.py` and `__main__.py`; no `resolve_dsn`.

### S2 - schema in migrations, digest keys

**C7** - No `CREATE TABLE`, `ALTER TABLE` or `CREATE INDEX` string is left in a `.py` file outside the runners, `store/lessons.py` excepted (AC 7) [r4 39]
Proof: run suite | test_ddl_only_in_migrations PASSED
Red: inline DDL in 3 more store files.

**C8** - `0010` creates `store_meta` and an empty `lessons`; lessons follow door 16; opening a store never resolves the lessons DSN (AC 8) [new A3]
Proof: run suite | test_legacy_route_uses_the_lessons_database PASSED
Proof: run suite | test_identity_route_uses_the_identity_database PASSED
Proof: run suite | test_legacy_route_in_the_identity_database PASSED
Proof: run suite | test_open_does_not_resolve_lessons_dsn PASSED
Proof: run suite | test_0010_creates_store_meta_and_lessons PASSED
Red: no `0010`, no route.

**C9** - A newer store raises `StoreSchemaTooNew` before any read or write, and the CLI exits 2 with the exact line (AC 9) [r4 40]
Proof: run suite | test_schema_too_new PASSED
Red: the runner ignores the version.

**C10** - Notes and keyless memories dedupe on sha256 digests that `0009` backfills; keyed rows keep their index (AC 10) [r4 42]
Proof: run suite | test_digest_keys PASSED
Proof: run suite | test_digest_backfill PASSED
Red: no digest columns.

**C11** - The documented downgrade of `0009`, read from `docs/storage.md`, reverts and re-applies to the same end state (AC 11) [new A4]
Proof: run suite | test_0009_downgrade_and_reupgrade PASSED
Proof: run suite | test_0009_downgrade_section PASSED
Red: no `0009` and no `docs/storage.md`.

### S3 - no silent skips in CI, no live database

**C12** - Under `CI=1` or `CI=true` a `pg` or `http` test that would skip fails, and CI runs with those settings (AC 12) [r4 52]
Proof: run suite | test_skip_becomes_failure_under_ci PASSED
Proof: run suite | test_module_level_skip_becomes_failure_under_ci PASSED
Proof: run suite | test_marked_files_declare_their_marker_first PASSED
Proof: run suite | test_ci_workflow_uses_the_markers PASSED
Red: the skips stay skips; no markers; no `CI` or `-m` in the workflow.

**C13** - The suite's default URL is unreachable, every connect to a guarded loopback port is refused in the process and its children, and a refusal fails the run (AC 13) [new A2]
Proof: run suite | test_default_url_is_unreachable_under_pytest PASSED
Proof: run suite | test_5433_is_always_guarded PASSED
Proof: run suite | test_refused_connect_fails_the_run PASSED
Proof: run suite | test_child_process_is_guarded PASSED
Proof: run suite | test_container_on_guarded_port_fails_setup PASSED
Proof: run suite | test_postgres_files_are_marked PASSED
Proof: run suite | test_pg_url_defaults PASSED
Red: no guard; the stand-in accepts a connection.

**C14** - The `_get_*_store` seams return the protocols of `open_store("default")` and the fixtures keep testing what they test (AC 14) [new A5]
Proof: run suite | test_seams_wrap_open_store PASSED
Proof: run suite | test_record_tool_failure_creates_the_table_on_a_fresh_database PASSED
Red: the seams build stores directly.

**C15** - Each of the 11 Linux connect paths to the stand-in port is refused before it connects, and `import uvloop` raises `ImportError` (AC 15) [new A6]
Proof: run suite | test_every_connect_path_is_refused[socket_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[socket_connect_ex] PASSED
Proof: run suite | test_every_connect_path_is_refused[create_connection] PASSED
Proof: run suite | test_every_connect_path_is_refused[selector_create_connection] PASSED
Proof: run suite | test_every_connect_path_is_refused[selector_sock_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[asyncpg_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[asyncpg_create_pool] PASSED
Proof: run suite | test_every_connect_path_is_refused[psycopg_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[psycopg_connection_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[psycopg_async_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[psycopg2_connect] PASSED
Proof: run suite | test_uvloop_is_blocked PASSED
Red: each path connects (1 accepted).

**C16** - The unreachable default is in force while pytest collects (AC 16) [new A7]
Proof: run suite | test_default_in_force_at_collection PASSED
Red: collection-time imports get the operator's value.

**C17** - A child with its own environment keeps the guard (AC 17) [new A8]
Proof: run suite | test_child_with_custom_pythonpath_is_guarded PASSED
Proof: run suite | test_no_test_drops_the_guard_path PASSED
Red: the child connects; 3 files drop the path.

**C18** - The stand-in port counts only while the guard is on, and no test targets the real port (AC 18) [new A9]
Proof: run suite | test_stand_in_port_is_test_only PASSED
Proof: run suite | test_no_test_targets_the_real_port PASSED
Red: no guarded set; the second is a guard, break: planted sources it must report.

**C19** - Self-test refusals stay out of the session count, and any other refusal fails the run (AC 19) [new A10]
Proof: run suite | test_self_tests_leave_session_count_unchanged PASSED
Proof: run suite | test_refusal_outside_self_tests_still_fails_the_run PASSED
Proof: run suite | test_count_file_allow_list PASSED
Red: no count.

**C20** - The guard imports no `asyncio` and no driver at child startup, and wraps a driver on its first import (AC 20) [new A11]
Proof: run suite | test_guard_is_lazy PASSED
Proof: run suite | test_wrappers_install_on_first_import PASSED
Red: no guard module.

**C21** - 5433 is in test code only as `REAL_DB_PORT` in `tests/_netguard/ports.py` (AC 21) [new A12]
Proof: run suite | test_no_literal_5433_in_tests PASSED
Red: 15 lines and one bare number in 7 files.

**C22** - `_truncate_all` refuses a guarded port on loopback before it imports `asyncpg` or connects (AC 22) [new A13]
Proof: run suite | test_truncate_all_refuses_guarded_port PASSED
Proof: run suite | test_truncate_refusal_is_independent_of_hooks PASSED
Red: the listener accepts a connection.

**C23** - A driver loaded before the guard is wrapped at install, and a session with no guard fails at its start (AC 23) [new A14]
Proof: run suite | test_preloaded_modules_are_wrapped[psycopg] PASSED
Proof: run suite | test_preloaded_modules_are_wrapped[psycopg2] PASSED
Proof: run suite | test_both_preloaded_cases_always_run PASSED
Proof: run suite | test_session_start_asserts_guard PASSED
Red: no guard; with a finder only, and with the psycopg2 wrapper left out: body spy 1, 0 accepts (the audit hook refuses the socket).

**C24** - An inherited stand-in port or count file stops the session, except in an inner session of a self-test (AC 24) [new A15]
Proof: run suite | test_inherited_test_port_fails_the_session PASSED
Proof: run suite | test_inherited_count_file_fails_the_session PASSED
Proof: run suite | test_inner_sessions_may_inherit PASSED
Red: the session runs.

**C25** - The jobs `test` and `full-suite` run the exact preflight step before pytest, and it stops on anything but a clean `ss` (AC 25) [new A16]
Proof: run suite | test_pytest_jobs_run_preflight PASSED
Proof: run suite | test_preflight_script_fails_closed PASSED
Red: the step came first (plan); break: the step removed from `full-suite`.

## Coverage

| Set (size) | Member -> proof | Unproven |
| --- | --- | --- |
| acceptance criteria (25) | `1` C1 · `2` C2 · `3` C3 · `4` C4 · `5` C5 · `6` C6 · `7` C7 · `8` C8 · `9` C9 · `10` C10 · `11` C11 · `12` C12 · `13` C13 · `14` C14 · `15` C15 · `16` C16 · `17` C17 · `18` C18 · `19` C19 · `20` C20 · `21` C21 · `22` C22 · `23` C23 · `24` C24 · `25` C25 | - |
| one-way doors (6) | `3 store identity` C4 · `5 schema contract` C7 · `14 digest migration` C10 · `14 downgrade` C11 · `16 lessons route` C8 · `17 test guard` C13 | - |
| Linux connect paths (11) | `socket_connect` C15 · `socket_connect_ex` C15 · `create_connection` C15 · `selector_create_connection` C15 · `selector_sock_connect` C15 · `asyncpg_connect` C15 · `asyncpg_create_pool` C15 · `psycopg_connect` C15 · `psycopg_connection_connect` C15 · `psycopg_async_connect` C15 · `psycopg2_connect` C15 | - |
| preloaded drivers (2) | `psycopg` C23 · `psycopg2` C23 | - |
| preflight examples (6) | `nothing listens` C25 · `listener` C25 · `stderr` C25 · `exit 1` C25 · `exit 127` C25 · `variable set` C25 | - |
| lessons route examples (4) | `legacy` C8 · `identity` C8 · `same database` C8 · `unset` C8 | - |
| inline DDL modules (4) | `decisions` C7 · `failures` C7 · `outcomes` C7 · `lessons (allowed)` C7 | - |

## Swept

- validation: C4, C9, C24
- failure modes: C9, C22, C25
- idempotency: C5, C10, C11
- authorization: n/a - no new data path, permission or credential (plan, Flags)
- concurrency: existing - F0.3's advisory lock in `pg_migrations.py`, which `0009` and `0010` run under
- data lifecycle: C8, C10, C11
- dependency failure: C1, C13
- state transitions: C8, C11
- observability: C13, C19, C20

## Handoff

- **Settled mid-build:** none
- **Dispatched:** none
- **Boundary:** none
- **Abandoned:** none
