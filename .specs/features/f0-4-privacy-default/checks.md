# F0.4 capture closed by default checks

Build: `ruff check src`; `python3 -m compileall -q src`
Run local: `python3 -m pytest tests/identity tests/doctor tests/mcp/test_identity_gate_through_protocol.py tests/activity/test_import_gate.py tests/activity/test_importer.py tests/cli/test_status_identity.py tests/cli/test_adr_sync_identity.py -v --ignore=tests/identity/test_migration.py`
Run pg: `python3 -m pytest tests/identity/test_migration.py -v`
Plan: `.specs/features/f0-4-privacy-default/plan.md`

38 checks in 6 slices · 4 one-way doors · 0 open, of which 0 block

Check ids are the plan's criterion numbers. Tests: atdd. The `pg` group needs Docker (testcontainers); this build host has none, so it is run by the CI full-suite job.

## Checks

### S1 - one explicit declaration per machine

**C1** - `axon bootstrap --identity` with an existing dir and `a,b` writes exactly version 1, store `default`, a `declared_at` ending in `Z`, the absolute dir and `["a", "b"]` (0600 on POSIX), prints `identity declared: store default at <path>`, exits 0 (AC 1)
Proof: run local | test_declares_identity_file PASSED
Red: before the code exists.

**C2** - The identity path is `<parent of AXON_CONFIG>/identity.toml`, else the per-OS global config dir, with every edge example of AC 2 (AC 2)
Proof: run local | test_identity_path PASSED
Red: before the code exists.

**C3** - A gate with neither flag nor variable, or an invalid value, exits 2 with the AC 3 stderr text and writes nothing; names come out stripped, lowercased, deduplicated, sorted (AC 3)
Proof: run local | test_gate_values_and_errors PASSED
Red: before the code exists.

**C4** - A rerun with equal values leaves the bytes and prints `unchanged` (exit 0); different values or an invalid file exit 1 unless `--replace` (AC 4)
Proof: run local | test_rerun_is_idempotent_and_replace_is_explicit PASSED
Red: before the code exists.

**C5** - `--identity` with any of 4 global flags, or any of 3 identity flags without it, exits 2; plain `bootstrap` still needs `--engine`/`--vault` (AC 5)
Proof: run local | test_identity_is_exclusive PASSED
Proof: run local | test_plain_bootstrap_still_needs_engine_and_vault PASSED
Red: before the code exists.

**C6** - `bootstrap --identity` creates exactly one file; `store = "personal"` is `identity_invalid` (AC 6)
Proof: run local | test_only_the_identity_file_is_created PASSED
Proof: run local | test_store_other_than_default_is_invalid PASSED
Red: before the code exists.

**C7** - `axon init` without a valid identity prints the note line and exits 0 (AC 7)
Proof: run local | test_init_prints_the_note_without_identity PASSED
Red: before the code exists.

### S2 - capture and writes refuse

**C8** - Without identity both hooks exit 0 with one `[axon] capture refused:` line, run no step, write nothing, and count 1 `identity_missing` with the payload cwd (AC 8)
Proof: run local | test_hooks_refuse_and_exit_0 PASSED
Red: before the code exists.

**C9** - Without identity `git_event commit` writes no decision draft, lesson draft or row, exits 0 and counts the refusal (AC 9)
Proof: run local | test_git_event_refuses_and_exits_0 PASSED
Red: before the code exists.

**C10** - Each of the 13 CLI write commands exits 1 with the refusal line, leaves rows and files unchanged, and calls no collaborator first (AC 10)
Proof: run local | test_cli_write_refuses PASSED
Proof: run local | test_refusal_comes_before_any_collaborator PASSED
Red: before the code exists.

**C11** - Each of 8 MCP write tools is denied `DENY_IDENTITY_MISSING` with `identity_code`, recorded once; the 7 read tools return normally (AC 11)
Proof: run local | test_write_tools_denied_read_tools_work PASSED
Red: before the code exists.

**C12** - The 18 store write methods raise `IdentityMissingError` before the database; the AST guard flags every unguarded SQL write under `src/axon` and passes its self-test (AC 12)
Proof: run local | test_store_writes_refuse PASSED
Proof: run local | test_every_sql_write_is_guarded PASSED
Red: before the code exists.

**C13** - Unparseable TOML, `version != 1`, another store or a wrong gate type refuse with `identity_invalid` (AC 13)
Proof: run local | test_invalid_identity_files PASSED
Red: before the code exists.

**C14** - Without identity the read commands keep working and `status` prints the identity line first (AC 14)
Proof: run local | test_reads_without_identity PASSED
Red: before the code exists.

### S3 - the gates fail closed

**C15** - `restricted_root` is configured only for `none` or an absolute existing directory, else capture refuses `restricted_root_unconfigured` (AC 15)
Proof: run local | test_restricted_root_configured PASSED
Red: before the code exists.

**C16** - With a file-only restricted path, import skips a session with no workspace as `unknown workspace` (AC 16)
Proof: run local | test_unknown_workspace_skipped_with_file_gate PASSED
Red: before the code exists.

**C17** - With `none`, import skips nothing for restriction and imports an unknown workspace (AC 17)
Amended by Sammy 2026-11-29 (proof and red only; the criterion is unchanged). `"none"` is declared in the identity file (`file`) or set as `AXON_RESTRICTED_ROOT=none` (`variable`); `axon activity import --harness claude-code --path <export.jsonl>` runs through `CliRunner` with one event and no workspace, with `PostgresActivityRepository` and `ActivityService` replaced by in-memory recorders; exit 0, `skipped == {}`, the recorder received that event and `imported` is 1; `importer.RESTRICTED_ROOT` is not set.
Proof: run local | test_declared_none_imports[file] PASSED
Proof: run local | test_declared_none_imports[variable] PASSED
Red: on base `[variable]` reports `skipped == {"unknown workspace": 1}` and the recorder receives nothing; `[file]` passes on base and is a guard.

**C18** - `work_projects` is configured by env names or a valid file list; unconfigured `get_adrs` returns the message and never raises (AC 18)
Proof: run local | test_work_projects_configured PASSED
Proof: run local | test_get_adrs_needs_ctx_work_when_unconfigured PASSED
Red: before the code exists.

**C19** - A file-only `ProjX` needs `ctx='work'` in `get_adrs` and `adr sync` files it under `work/` (AC 19)
Proof: run local | test_work_projects_from_file PASSED
Proof: run local | test_file_gate_routes_to_work PASSED
Red: before the code exists.

**C20** - A write tool with `ctx="work"` is denied `DENY_RESTRICTED_TOOL_WRITE` with or without identity (AC 20)
Proof: run local | test_ctx_work_denial_comes_first PASSED
Proof: `python3 -m pytest tests/mcp/test_risk_gate_through_protocol.py -v`
Red: guard: deliberate break, identity check placed before the ctx check.

### S4 - doctor and status

**C21** - `doctor` prints `[FAIL] capture.identity` with the detail and suggestion and exits 2; `[ ok ]` with a valid identity (AC 21)
Proof: run local | test_doctor_fails_without_identity PASSED
Proof: run local | test_doctor_ok_with_identity PASSED
Red: before the code exists.

**C22** - Unconfigured privacy gates are `[FAIL]` and set exit 2; configured ones are `[ ok ]` and never print project names (AC 22)
Proof: run local | test_privacy_gates_count_in_exit_code PASSED
Proof: `python3 -m pytest tests/doctor/test_checks_privacy_gates.py -v`
Red: before the code exists.

**C23** - Each refusal updates the record once per door 4; an F0.2 record reads as `spool_not_ignored`; doctor shows the door 4 line and suggestion (AC 23)
Proof: run local | test_identity_refusal_is_recorded PASSED
Proof: run local | test_f02_file_without_new_keys_is_seeded PASSED
Proof: run local | test_doctor_and_status_read_an_f02_file PASSED
Proof: run local | test_f02_refusal_keeps_its_last_dir PASSED
Proof: run local | test_backstop_raises_without_recording PASSED
Proof: run local | test_two_refusals_in_a_row_count_two PASSED
Proof: run local | test_suggestion_follows_last_code PASSED
Proof: run local | test_two_writers_use_distinct_temp_files PASSED
Red: before the code exists.

**C24** - `status` prints the identity line then the refusal line before any store query (AC 24)
Proof: run local | test_status_first_lines PASSED
Red: before the code exists.

### S5 - migration

**C25** - `bootstrap --identity` on a database with rows changes no row and opens no connection (AC 25)
Proof: run pg | test_bootstrap_identity_touches_no_data PASSED
Red: CI only (needs Docker); the command does not exist at base.

**C26** - Refused, then declared, `activity backfill` stores the fixture transcript's events (AC 26)
Proof: run pg | test_skipped_then_declared_backfills_activity PASSED
Red: CI only (needs Docker).

**C27** - An autouse fixture isolates and seeds an identity for every test, `no_identity` removes it, and the full suite is green (AC 27)
Proof: `test "$(grep -c 'def no_identity' tests/conftest.py)" = 1`
Red: grep prints 0 at base; full suite is run by the CI full-suite job.

### S6 - no spool on refusal, fixed places

**C28** - A refused save, drain or ingest creates, moves and quarantines no spool file (AC 28)
Proof: run local | test_save_with_spool_reraises PASSED
Proof: run local | test_drain_refuses_without_quarantine PASSED
Proof: run local | test_ingest_events_refuses_before_spool PASSED
Red: before the code exists.

**C29** - The four hook call sites sit where AC 29 places them, per its three examples (AC 29)
Proof: run local | test_call_sites PASSED
Red: before the code exists.

**C30** - Flag-dependent commands: dry runs, `collect` and `session --ctx` work; the write forms exit 1 (AC 30)
Proof: run local | test_flag_dependent_commands PASSED
Red: before the code exists.

**C31** - `doctor --ci` lists `capture.identity`, both privacy gates as FAIL and `capture.spool_refusals`, version `1`; human doctor exits 2 (AC 31)
Proof: run local | test_ci_json_lists_identity_and_gates PASSED
Red: before the code exists.

**C32** - `is_restricted` uses the override, else `resolve_gates()` per call; never raises; no `client-a` fallback (AC 32)
Proof: run local | test_without_the_variable_the_identity_gate_decides PASSED
Proof: run local | test_an_empty_variable_falls_back_to_the_identity_gate PASSED
Proof: run local | test_is_restricted_gate_cases PASSED
Proof: run local | test_the_restricted_tree_comes_from_the_environment PASSED
Proof: run local | test_a_tilde_in_the_variable_means_the_home_directory PASSED
Red: before the code exists.

**C33** - README and SETUP each carry the declaration line once; `.env.example` has no `client-a` (AC 33)
Proof: `test "$(grep -c 'axon bootstrap --identity' README.md)" = 1 && test "$(grep -c 'axon bootstrap --identity' SETUP.md)" = 1 && ! grep -q client-a .env.example`
Red: base prints 0, 0 and 3.

**C34** - `compact-hook` stores and spools nothing for a restricted session or a failing check, with the exact line; others are saved (AC 34)
Proof: run local | test_restricted_compact_is_skipped PASSED
Proof: run local | test_check_error_fails_closed PASSED
Proof: run local | test_unrestricted_compact_is_saved PASSED
Red: before the code exists.

**C35** - An unwritable record keeps one stderr line and exit 0; a missing parent is created (AC 35)
Proof: run local | test_unwritable_record_keeps_one_line PASSED
Proof: run local | test_missing_parent_dir_is_created PASSED
Red: before the code exists.

**C36** - Backslash and quote values round-trip through `tomllib`; control characters exit 2 and write nothing (AC 36)
Proof: run local | test_round_trip_with_backslash_and_quote PASSED
Proof: run local | test_control_character_is_rejected PASSED
Red: before the code exists.

**C37** - `session save` stores and spools nothing for a restricted transcript or a failing check (AC 37)
Proof: run local | test_restricted_transcript_is_skipped PASSED
Proof: run local | test_check_error_fails_closed PASSED
Proof: run local | test_unrestricted_transcript_is_saved PASSED
Red: before the code exists.

**C38** - A corrupt record shows the doctor and status lines, raises nothing, and the next capture refusal rewrites it (AC 38)
Proof: run local | test_corrupt_record_is_shown_and_rewritten PASSED
Red: before the code exists.

## Coverage

| Set (size) | Member -> proof | Unproven |
| --- | --- | --- |
| acceptance criteria (38) | `1` C1 · `2` C2 · `3` C3 · `4` C4 · `5` C5 · `6` C6 · `7` C7 · `8` C8 · `9` C9 · `10` C10 · `11` C11 · `12` C12 · `13` C13 · `14` C14 · `15` C15 · `16` C16 · `17` C17 · `18` C18 · `19` C19 · `20` C20 · `21` C21 · `22` C22 · `23` C23 · `24` C24 · `25` C25 · `26` C26 · `27` C27 · `28` C28 · `29` C29 · `30` C30 · `31` C31 · `32` C32 · `33` C33 · `34` C34 · `35` C35 · `36` C36 · `37` C37 · `38` C38 | - |
| one-way doors (4) | `file format` C1, C13, C36 · `file location` C2 · `refusal contract` C11, C20 · `record extension` C23, C35, C38 | - |
| hook entry points (3) | `session-hook` C8 · `compact-hook` C8 · `git_event` C9 | - |
| CLI write commands (13), table-driven over all 13 | C10 table-driven, 13 | - |
| MCP tools (15) plus get_adrs, table-driven | C11 table-driven, 15; C18 get_adrs | - |
| store write methods (18), table-driven | C12 table-driven, 18 | - |
| capture codes (3) | `identity_missing` C8 · `identity_invalid` C13 · `restricted_root_unconfigured` C15 | - |
| non-CLI refusal paths (2) | `drain_pending` C28 · `ingest_events` C28 | - |

## Swept

- validation: C2, C3, C13, C15, C36
- failure modes: C28, C34, C35, C37, C38
- idempotency: C4, C23
- authorization: C10, C11, C12, C20
- concurrency: C23
- data lifecycle: C25, C26
- dependency failure: C24, C35
- state transitions: C4, C26
- observability: C21, C23, C24, C31

## Handoff

- **Settled mid-build:** none
- **Dispatched:** none
- **Boundary:** none yet
- **Abandoned:** none
