# F1.1a storage protocols checks

Build: `ruff check src`; `python3 -m compileall -q src`
Run suite: `python3 -m pytest tests/characterization tests/storage tests/activity/test_service_protocol.py tests/mcp/test_server_store_lifecycle.py tests/http/test_serve_http_lifecycle.py tests/store/test_lessons_route.py tests/store/test_digest_keys.py tests/store/test_pg_migrations.py tests/test_docs_storage.py tests/test_ci_no_silent_skips.py tests/test_no_live_database.py tests/test_store_seams.py tests/test_suite_never_writes_to_the_live_store.py tests/config/test_runtime_pg.py tests/config/test_ci_preflight.py tests/observability/test_traced_tool_failure_persists.py tests/test_dotenv_under_guard.py tests/hooks/test_context_lesson_store.py tests/hooks/test_context_lesson_catalogue.py -v -rs`
Plan: `.specs/features/f1-1a-protocols/plan.md`

34 checks in 5 slices · 6 one-way doors · 0 open, of which 0 block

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
Proof: run suite | test_the_db_path_seam_is_gone PASSED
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
Proof: run suite | test_a_tool_failure_lands_in_the_table_from_a_cold_schema PASSED
Red: the seams build stores directly.

**C15** - Each of the 11 Linux connect paths to the stand-in port is refused before it connects, and `import uvloop` raises `ImportError` (AC 15) [new A6]
Proof: run suite | test_every_connect_path_is_refused[socket_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[socket_connect_ex] PASSED
Proof: run suite | test_every_connect_path_is_refused[create_connection] PASSED
Proof: run suite | test_every_connect_path_is_refused[selector_create_connection] PASSED
Proof: run suite | test_every_connect_path_is_refused[selector_sock_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[asyncpg_connect] PASSED
Proof: run suite | test_every_connect_path_is_refused[asyncpg_create_pool] PASSED
Proof: run suite | test_every_connect_path_is_refused[psycopg_connect] SKIPPED
Proof: run suite | test_every_connect_path_is_refused[psycopg_connection_connect] SKIPPED
Proof: run suite | test_every_connect_path_is_refused[psycopg_async_connect] SKIPPED
Proof: run suite | test_every_connect_path_is_refused[psycopg2_connect] SKIPPED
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

### S4 - fix round of review 6105751422

These checks are criteria 1-9 of the fix plan (`pr251-review-fixes`, sha256 b617b890, approved in the plan
copy), marked `(fix N)`. The amendments A1-A5 are in the plan copy's last section.

**C26** - `docs/storage.md` holds one section `Upgrading past migration 0009` before `Code downgrade after 0009`, with its five points, says lesson operations on the `legacy` route need the main database, and says only AXON from this change on refuses a newer schema (fix 1)
Proof: run suite | test_0009_upgrade_section PASSED
Proof: run suite | test_legacy_lessons_need_the_main_database PASSED
Proof: run suite | test_only_this_version_on_refuses_a_newer_schema PASSED
Red: no such heading and no such sentences.

**C27** - With `AXON_TEST_NETGUARD=1`, importing `axon.config.runtime` calls `load_dotenv` 0 times and leaves `AXON_PG_URL` and `AXON_LESSONS_PG_URL` unset; without it, 2 calls as before (fix 2)
Proof: run suite | test_no_env_file_is_read_under_the_guard PASSED
Red: the child makes 2 calls and prints the stand-in's DSNs.

**C28** - With `AXON_CONFIG` unset, blank or relative, `resolve_dsn("default")` returns `AXON_PG_URL` whatever `./axon.toml` or `./prometheus.toml` say; an absolute path, also after `~`, applies the table; `docs/storage.md` says so and names the three scripts (fix 3)
Proof: run suite | test_a_folder_file_names_no_dsn[axon.toml] PASSED
Proof: run suite | test_a_folder_file_names_no_dsn[prometheus.toml] PASSED
Proof: run suite | test_a_relative_axon_config_names_no_dsn PASSED
Proof: run suite | test_the_dsn_table_is_documented_as_axon_config_only PASSED
Proof: run suite | test_the_dsn_comes_from_the_default_identity PASSED
Red: the folder file's variable wins in all three cases; the docs say `axon.toml` can name one.

**C29** - While a store of `open_process_store` is held on the running loop, `process_store()` returns that object and reads no config file or DSN variable, also after a failed first open, until `close_process_store`; `StoreSchemaTooNew` drops the hold (fix 4)
Proof: run suite | test_a_held_store_reads_no_config_file PASSED
Proof: run suite | test_a_held_store_ignores_another_dsn_until_closed PASSED
Proof: run suite | test_a_newer_schema_drops_the_hold_and_a_down_database_does_not PASSED
Proof: run suite | test_one_open_per_process PASSED
Red: `TOMLDecodeError` from `process_store()`, and a second store for the changed variable.

**C30** - `_truncate_all` raises `GuardedTruncateRefused` before importing `asyncpg`, with 0 accepted connections and 0 counted refusals, for a guarded port given by the `port` query parameter or by `PGPORT`; the message names host and port, never the password (fix 5)
Proof: run suite | test_truncate_all_refuses_a_port_given_outside_the_authority[query] PASSED
Proof: run suite | test_truncate_all_refuses_a_port_given_outside_the_authority[pgport] PASSED
Red: no `GuardedTruncateRefused`; the connect is tried and the audit hook stops it (1 refusal).

**C31** - `update_context_file` with a store that has a `bound_store` reads the lesson catalogue from `bound_store.lessons` and calls `process_store()` 0 times; without one it calls it 1 time, as before (fix 6)
Proof: run suite | test_the_catalogue_comes_from_the_bound_store PASSED
Proof: run suite | test_a_machine_without_the_lessons_dsn_still_gets_its_context_file PASSED
Red: `process_store()` is called 1 time and the bound store's lesson is absent.

**C32** - 0 modules under `src/axon/` outside `src/axon/store/` construct `SessionStore`, `FailureStore`, `OutcomeStore` or a `Postgres*Repository`, or call `ensure_schema` or `migrate_database` (fix 7)
Proof: run suite | test_nothing_outside_store_reaches_the_old_schema_path PASSED
Red: none by design (true at 154cf5a). Break: one such call planted in `hooks/file_bridge.py`; the test names file and line.

**C33** - On a store newer than the code, `session-save`, `session-hook` and `compact-hook` exit 0, write 1 spool file and leave the database as it was; the post-commit git hook exits 0, captures no decision, writes the lesson draft file and leaves the database as it was (fix 8)
Proof: run suite | test_session_hooks_spool_and_change_nothing[session-save] PASSED
Proof: run suite | test_session_hooks_spool_and_change_nothing[session-hook] PASSED
Proof: run suite | test_session_hooks_spool_and_change_nothing[compact-hook] PASSED
Proof: run suite | test_the_git_hook_captures_nothing PASSED
Proof: run suite | test_schema_too_new PASSED
Proof: run suite | test_a_server_refuses_to_start PASSED
Red: none by design (today's behaviour). Break: `StoreSchemaTooNew` re-raised in `_save_session_memory_with_spool` and in the git hook's handler; all four cases fail.

**C34** - This file records these checks and runs, its Linux connect paths row names the 4 `psycopg` ids as skipped, and the pull request's description names D1, D2 and `0009` instead of saying that no output or behaviour changes (fix 9)
Proof: walk - read the row and the pull request's description on the final head (Vera, Rita); no test
Red: none - text only.

## Coverage

| Set (size) | Member -> proof | Unproven |
| --- | --- | --- |
| acceptance criteria (25) | `1` C1 · `2` C2 · `3` C3 · `4` C4 · `5` C5 · `6` C6 · `7` C7 · `8` C8 · `9` C9 · `10` C10 · `11` C11 · `12` C12 · `13` C13 · `14` C14 · `15` C15 · `16` C16 · `17` C17 · `18` C18 · `19` C19 · `20` C20 · `21` C21 · `22` C22 · `23` C23 · `24` C24 · `25` C25 | - |
| one-way doors (6) | `3 store identity` C4 · `5 schema contract` C7 · `14 digest migration` C10 · `14 downgrade` C11 · `16 lessons route` C8 · `17 test guard` C13 | - |
| Linux connect paths (11) | `socket_connect` C15 · `socket_connect_ex` C15 · `create_connection` C15 · `selector_create_connection` C15 · `selector_sock_connect` C15 · `asyncpg_connect` C15 · `asyncpg_create_pool` C15 · `psycopg_connect` C15 · `psycopg_connection_connect` C15 · `psycopg_async_connect` C15 · `psycopg2_connect` C15 | skipped in CI, no real driver installed: `psycopg_connect`, `psycopg_connection_connect`, `psycopg_async_connect`, `psycopg2_connect` |
| preloaded drivers (2) | `psycopg` C23 · `psycopg2` C23 | - |
| preflight examples (6) | `nothing listens` C25 · `listener` C25 · `stderr` C25 · `exit 1` C25 · `exit 127` C25 · `variable set` C25 | - |
| lessons route examples (4) | `legacy` C8 · `identity` C8 · `same database` C8 · `unset` C8 | - |
| inline DDL modules (4) | `decisions` C7 · `failures` C7 · `outcomes` C7 · `lessons (allowed)` C7 | - |
| fix round criteria (9) | `fix 1` C26 · `fix 2` C27 · `fix 3` C28 · `fix 4` C29 · `fix 5` C30 · `fix 6` C31 · `fix 7` C32 · `fix 8` C33 · `fix 9` C34 | - |
| upgrade note points (5) | `a which commands` C26 · `b order` C26 · `c table sizes` C26 · `d older saves` C26 · `e no code-only rollback` C26 | - |
| files that name no DSN (3) | `folder axon.toml` C28 · `folder prometheus.toml` C28 · `relative AXON_CONFIG` C28 | - |
| held store examples (3) | `invalid TOML` C29 · `another variable` C29 · `after close` C29 | - |
| truncate port forms (2) | `query` C30 · `pgport` C30 | - |
| spool or skip on a newer schema (4) | `session-save` C33 · `session-hook` C33 · `compact-hook` C33 · `git post-commit` C33 | - |

## Swept

- validation: C4, C9, C24, C28, C30
- failure modes: C9, C22, C25, C29, C33
- idempotency: C5, C10, C11
- authorization: C28 - a folder's file no longer picks the database; no new permission or credential
- concurrency: existing - F0.3's advisory lock in `pg_migrations.py`, which `0009` and `0010` run under
- data lifecycle: C8, C10, C11, C26
- dependency failure: C1, C13, C29, C31
- state transitions: C8, C11, C29
- observability: C13, C19, C20

## Runs

Base B: `096c0ef9727c3b245419150accbeea712eb1af6a`. Every run of the first table merged into B. Run 46316840745 on B
(push, 9 of 9 jobs green) had no preflight step; from cba6dcd on, both pytest jobs printed
`ss exit=0 stdout=[] stderr=[]` in every run, except the full-suite job of 6f7aed3, whose break
removes that step. GitHub expires logs; copies with their sha256 are in the builder's evidence folder.

| # | Commit | Run | Full suite | What it proves |
| --- | --- | --- | --- | --- |
| 00 | 096c0ef | 46316840745 | 2324 passed, 3 skipped, 3 deselected | baseline |
| 01 | cba6dcd | 46321256029 | 2324 passed, 3 skipped, 3 deselected | preflight step, counts equal to B |
| 02 | 170374d | 46321714598 | 2330 passed, 3 skipped | C1 green before any production edit |
| 03 | a5ccd62 | 46322296511 | 6 failed, 2324 passed | C1 deliberate breaks: exactly its 6 tests; reverted in 41196ae |
| 04 | fc51783 | 46322659133 | 62 failed, 2341 passed | red of C12, C13, C15-C24 |
| 05 | ae69cc4 | 46323212225 | 2 failed, 2411 passed | the guard; the 2 failures are test faults (see differences) |
| 06 | 54e279a | 46323770934 | 2413 passed, 7 skipped | C12, C13, C15-C25 green, 0 refusals counted in the session |
| 07 | e151f73 | 46324268084 | 2 failed | finder only: both preloaded cases, spy 1, 0 accepts |
| 08 | 9dd9181 | 46324662936 | 1 failed | no psycopg2 wrapper at install: `[psycopg2]`, spy 1, 0 accepts |
| 09 | 6f7aed3 | 46325186939 | 1 failed | no preflight in `full-suite`: C25 names that job, also in py3.11 and py3.12 |
| 10 | 5016bcc | 46325696039 | 41 failed, 2413 passed | red of C2-C11 and C14 |
| 11 | 3fe4c03 | 46326310655 | 40 failed, 2414 passed | the same red, with the HTTP count and the lessons route failing for their own reason |
| 12 | 61d2382 | 46326884019 | 2 failed, 2452 passed | first implementation; the 2 failures are one exact row without the new column |
| 13 | 178e477 | 46327526147 | 2456 passed, 7 skipped, 3 deselected | all green, 9 of 9 jobs |
| 14 | 83fccd8 | 46328122958 | 1 failed, 2455 passed | one line per test (`-vv`); both preloaded ids 2 passed, 0 skipped; the skip mark fails `test_both_preloaded_cases_always_run` |
| 15 | 3172ce2 | 46328982670 | 88 failed, 2368 passed | break: `open_store` resolves the lessons DSN; `test_open_does_not_resolve_lessons_dsn` fails |

The final head's run is in the pull request and in the builder's result, since this file is in it.
The 7 skips: matplotlib, the published lesson corpus and the canonical ROUTER.md (the 3 of B) and the
4 optional real `psycopg`/`psycopg2` cases of C15. None is marked `pg` or `http`.

Guard start-up, from the full-suite warning: `sitecustomize` 3.4 to 5.4 ms cumulative. Not proven
here: `axon --help` under 0.2 s with the guard (skipped under `CI`, plan Proof route).

Inventory of the live port at B: 15 lines in 7 files, and one bare number in
`tests/config/test_compose_file.py`; all moved to `REAL_DB_PORT` or to another port. The sensor
catches the integer and the whole number in any string or bytes.

Tests with no red of their own (guards): `test_both_preloaded_cases_always_run` (run 14),
`test_open_does_not_resolve_lessons_dsn` (run 15), `test_no_test_targets_the_real_port` and the
other static checks (planted sources inside each test), `test_preflight_script_fails_closed` (its
stand-ins), C25 as a whole (run 09).

Differences from the plan's text, for review:

- Build steps 4 and 5 were implemented in one commit (61d2382), after one red (10, 11).
- The inline DDL that moved is migration `0011_moved_inline_tables`; the plan names only 0009 and 0010.
- `open_store` takes an extra keyword, `migrate=False`, for `backfill --dry-run`, which must not migrate.
- A database that is down does not fail the open: the first operation reports it, as before. A newer
  schema fails the open. Servers bound their startup open to 5 s and start anyway.
- On the legacy lessons route a lesson operation now needs the identity database too, to read its
  route. Guessing the route could write where other processes do not read.
- `ensure_schema()`/`init()` stay on the Postgres classes for the store tests; they only call the runner.
- The hooks keep one answer to a store they cannot use (spool or skip), also for a newer schema; every
  other command and both servers end with exit 2.
- `summary_digest` of a keyed row follows the summary it shows, so a re-upgrade changes nothing.
- The skip at collection is turned into a failure in `pytest_make_collect_report`, not in
  `pytest_collectreport`: there the report can still be changed for every later reader.
- The guard also refuses `0.0.0.0`, `::`, a host that does not resolve, a libpq target with no host or
  with a service and no port, on a guarded port.
- `pool` case of C15: `min_size=0` and one `acquire`, because asyncpg's pool also dials on its own.
- `AXON_NETGUARD_PARENT_SESSION` is the count file itself; it is removed at process exit.
- `axon adr add` and the MCP session store no longer create an empty `<engine>/data` folder.

### Fix round of review 6105751422

`master` moved to `a254aeef7d03d7ddb2def6f7b9fff0a35cc4baa6` (#252) before this round, so B is that
commit and its `push` run 46455633888 (9 of 9 jobs green) is the baseline; it has no preflight step.
Every run below says `Merge <head> into a254aeef...`, and its three pytest jobs print
`ss exit=0 stdout=[] stderr=[]` and `door 17: 0 refused connection attempt(s)`.

| # | Commit | Run | Full suite | What it proves |
| --- | --- | --- | --- | --- |
| 16 | a254aee (B) | 46455633888 | 2324 passed, 3 skipped, 3 deselected | baseline |
| 17 | 255f974 | 46458534761 | 14 failed, 2461 passed, 7 skipped, 3 deselected | red of C26-C31; C32 and C33 pass; py3.11 and py3.12: 1 failed (C31), 252 passed |
| 18 | 0732d29 | 46459746211 | 2475 passed, 7 skipped, 3 deselected | the fix: 9 of 9 jobs green; py3.11 and py3.12: 253 passed |
| 19 | 496e901 | 46460992448 | 5 failed, 2470 passed, 7 skipped, 3 deselected | break of C32 and C33: exactly its 5 tests |
| 20 | c4d42b8 | 46461992236 | 2475 passed, 7 skipped, 3 deselected | the revert (empty diff against 0732d29): 9 of 9 jobs green |

CI runs the suite with `-q -rs`, which prints no line for a passing test. A test of these checks is
read as passed from three things: it failed by name in run 17 or 19, it is in no failure and no skip
of runs 18 and 20, and the total of those runs is the 2456 of the head before this round plus the 19
new tests.

Failure of each red (run 17): C26 no such heading and sentences; C27 the child printed `2` calls and
the stand-in's DSNs; C28 the folder file's DSN in its three cases, and the docs words absent; C29
`TOMLDecodeError`, and a second store in two tests; C30 `LiveDatabaseGuardError` with 1 counted
refusal for `query` and for `pgport` (`asyncpg` read the port as the plan said); C31
`process_store()` called 1 time.

Failure of each break (run 19): C32 `src/axon/hooks/file_bridge.py:135 SessionStore`; C33
`session-save` exit 2, `session-hook` and `compact-hook` exit 0 with 0 spool files, the git hook
exit 1 with `StoreSchemaTooNew`.

The 7 skips are the same as before: matplotlib, the published lesson corpus, the canonical
ROUTER.md and the 4 real `psycopg`/`psycopg2` cases of C15.

Notes of this round, for review:

- F5, F6/D2 and D1 are amendments A3, A4 and A5 of the plan copy; they settle the notes above on
  `ensure_schema()`, the legacy lessons route and the hooks. F9, F10 and the duplicate test helper
  are left for F1.1b.
- The control child of C27 runs without `AXON_TEST_NETGUARD`, to show the 2 calls of today; it only
  imports `axon.config.runtime`.
- `validate_checks.py` passed with 0 errors before any code of this round. On this final file it
  reports 1 error, by design: the Linux connect paths row names its 4 skipped ids in `Unproven`
  (fix 9), where the validator wants `-`.
- Not proven: `?host=127.0.0.1:<port>` is not read by the libpq parser, so `_truncate_all` leaves it
  to the connect hooks; C33 runs the post-commit git hook, not post-merge; `serve-http --reload` on a
  newer schema.

## Handoff

- **Settled mid-build:** see `## Runs`, differences
- **Dispatched:** none
- **Boundary:** none
- **Abandoned:** none
