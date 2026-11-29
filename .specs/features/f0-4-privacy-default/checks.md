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
Red: base add3c9b, Linux (see Red evidence): `test_declares_identity_file` failed, `No such option: --identity`.

**C2** - The identity path is `<parent of AXON_CONFIG>/identity.toml`, else the per-OS global config dir, with every edge example of AC 2 (AC 2)
Proof: run local | test_identity_path PASSED
Red: absence only: `test_identity_path` and `test_relative_axon_config_is_invalid` failed against the stub (null-device path, nothing raised). The plan's stated red is that the module does not exist.

**C3** - A gate with neither flag nor variable, or an invalid value, exits 2 with the AC 3 stderr text and writes nothing; names come out stripped, lowercased, deduplicated, sorted (AC 3)
Proof: run local | test_gate_values_and_errors PASSED
Red: base add3c9b, Linux: `test_gate_values_and_errors` and `test_gate_values_and_errors_accepted` failed; base has no `--identity`.

**C4** - A rerun with equal values leaves the bytes and prints `unchanged` (exit 0); different values or an invalid file exit 1 unless `--replace` (AC 4)
Proof: run local | test_rerun_is_idempotent_and_replace_is_explicit PASSED
Red: base add3c9b, Linux: `test_rerun_is_idempotent_and_replace_is_explicit` failed (exit 2, not 0).

**C5** - `--identity` with any of 4 global flags, or any of 3 identity flags without it, exits 2; plain `bootstrap` still needs `--engine`/`--vault` (AC 5)
Proof: run local | test_identity_is_exclusive PASSED
Proof: run local | test_plain_bootstrap_still_needs_engine_and_vault PASSED
Red: base add3c9b, Linux: `test_identity_is_exclusive` failed (7 cases). `test_plain_bootstrap_still_needs_engine_and_vault` is a guard; its base failure is invalid (terminal colour codes split `--engine`) and it was not seen passing on base.

**C6** - `bootstrap --identity` creates exactly one file; `store = "personal"` is `identity_invalid` (AC 6)
Proof: run local | test_only_the_identity_file_is_created PASSED
Proof: run local | test_store_other_than_default_is_invalid PASSED
Red: base add3c9b, Linux: `test_only_the_identity_file_is_created` failed. `test_store_other_than_default_is_invalid` is absence only (stub).

**C7** - `axon init` without a valid identity prints the note line and exits 0 (AC 7)
Proof: run local | test_init_prints_the_note_without_identity PASSED
Red: base add3c9b, Linux: `test_init_prints_the_note_without_identity` failed (no note line). Guard passing on base: `test_init_is_silent_with_identity`.

### S2 - capture and writes refuse

**C8** - Without identity both hooks exit 0 with one `[axon] capture refused:` line, run no step, write nothing, and count 1 `identity_missing` with the payload cwd (AC 8)
Proof: run local | test_hooks_refuse_and_exit_0 PASSED
Red: base add3c9b, Linux: `test_hooks_refuse_and_exit_0` failed for both hooks (no refusal line); the later no-step and no-write assertions were not reached.

**C9** - Without identity `git_event commit` writes no decision draft, lesson draft or row, exits 0 and counts the refusal (AC 9)
Proof: run local | test_git_event_refuses_and_exits_0 PASSED
Red: base add3c9b, Linux: `test_git_event_refuses_and_exits_0` failed (no refusal line); the draft assertions were not reached.

**C10** - Each of the 13 CLI write commands exits 1 with the refusal line, leaves rows and files unchanged, and calls no collaborator first (AC 10)
Proof: run local | test_cli_write_refuses PASSED
Proof: run local | test_refusal_comes_before_any_collaborator PASSED
Red: base add3c9b, Linux: `test_cli_write_refuses` and `test_refusal_comes_before_any_collaborator` failed for all 13 commands (no refusal text); the later collaborator and snapshot assertions were not reached.

**C11** - Each of 8 MCP write tools is denied `DENY_IDENTITY_MISSING` with `identity_code`, recorded once; the 7 read tools return normally (AC 11)
Proof: run local | test_write_tools_denied_read_tools_work PASSED
Red: base add3c9b, Linux: `test_write_tools_denied_read_tools_work_write` failed for all 8 tools (a store was reached). Guard passing on base: `test_write_tools_denied_read_tools_work_read` (7).

**C12** - The 18 store write methods raise `IdentityMissingError` before the database; the AST guard flags every unguarded SQL write under `src/axon` and passes its self-test (AC 12)
Proof: run local | test_store_writes_refuse PASSED
Proof: run local | test_every_sql_write_is_guarded PASSED
Red: base add3c9b, Linux: `test_store_writes_refuse` failed with the database touched for 17 of 18 methods (`record_evidence_link` failed on argument validation and is not counted); `test_every_sql_write_is_guarded` listed unguarded writes. Guards passing on base: the scanner self-tests.

**C13** - Unparseable TOML, `version != 1`, another store or a wrong gate type refuse with `identity_invalid` (AC 13)
Proof: run local | test_invalid_identity_files PASSED
Red: absence only: `test_invalid_identity_files`, `test_missing_file` and `test_an_unreadable_file_is_invalid` call the stub, which raises nothing. `test_a_valid_file_is_accepted` passed on base only because of the stub.

**C14** - Without identity the read commands keep working and `status` prints the identity line first (AC 14)
Proof: run local | test_reads_without_identity PASSED
Red: base add3c9b, Linux: `test_reads_without_identity` failed for `status` (no identity line). Guards passing on base: the other five reads.

### S3 - the gates fail closed

**C15** - `restricted_root` is configured only for `none` or an absolute existing directory, else capture refuses `restricted_root_unconfigured` (AC 15)
Proof: run local | test_restricted_root_configured PASSED
Red: by a throwaway variant only (commit 9478e6e5, not in this PR, not run on the head): a workspace under a root declared only in the identity file was not skipped (`None == 'restricted cwd'`). `test_restricted_root_configured` is absence only (stub), so the configured/unconfigured and refusal rules have no behaviour red.

**C16** - With a file-only restricted path, import skips a session with no workspace as `unknown workspace` (AC 16)
Proof: run local | test_unknown_workspace_skipped_with_file_gate PASSED
Red: by a throwaway variant only (commit 4be6e748, run 46276536834, not in this PR, not run on the head): `None == 'unknown workspace'`. The test in this PR fails on base for a test artefact (it sets `importer.RESTRICTED_ROOT` to None) and is not counted.

**C17** - With `none`, import skips nothing for restriction and imports an unknown workspace (AC 17)
Amended by Sammy 2026-11-29 (proof and red only; the criterion is unchanged). `"none"` is declared in the identity file (`file`) or set as `AXON_RESTRICTED_ROOT=none` (`variable`); `axon activity import --harness claude-code --path <export.jsonl>` runs through `CliRunner` with one event and no workspace, with `PostgresActivityRepository` and `ActivityService` replaced by in-memory recorders; exit 0, `skipped == {}`, the recorder received that event and `imported` is 1; `importer.RESTRICTED_ROOT` is not set.
Proof: run local | test_declared_none_imports[file] PASSED
Proof: run local | test_declared_none_imports[variable] PASSED
Red: base add3c9b, Linux: `[variable]` failed, `{'unknown workspace': 1} == {}`; `[file]` passed and is a guard.

**C18** - `work_projects` is configured by env names or a valid file list; unconfigured `get_adrs` returns the message and never raises (AC 18)
Proof: run local | test_work_projects_configured PASSED
Proof: run local | test_get_adrs_needs_ctx_work_when_unconfigured PASSED
Red: base add3c9b, Linux: `test_get_adrs_needs_ctx_work_when_unconfigured` failed. `test_work_projects_configured` is absence only (stub). Guard passing on base: `test_get_adrs_ignores_the_restricted_root_gate`.

**C19** - A file-only `ProjX` needs `ctx='work'` in `get_adrs` and `adr sync` files it under `work/` (AC 19)
Proof: run local | test_work_projects_from_file PASSED
Proof: run local | test_file_gate_routes_to_work PASSED
Red: base add3c9b, Linux: `test_work_projects_from_file` and `test_file_gate_routes_to_work` failed.

**C20** - A write tool with `ctx="work"` is denied `DENY_RESTRICTED_TOOL_WRITE` with or without identity (AC 20)
Proof: run local | test_ctx_work_denial_comes_first PASSED
Proof: `python3 -m pytest tests/mcp/test_risk_gate_through_protocol.py -v`
Red: guard, passes on base (both cases). Two deliberate breaks of `policy/core.py`: (1) identity refusal before the ctx check, run 46276543548 on 9714293: `[False]` failed; (2) a valid identity allows a `write` before the ctx check, run 46279153930 on 71b7149: `[True]` failed (`ALLOW_PUBLIC`), as did `test_gate_decisions[write-work-False-DENY_RESTRICTED_TOOL_WRITE]` and `test_write_denied_for_restricted_ctx`.

### S4 - doctor and status

**C21** - `doctor` prints `[FAIL] capture.identity` with the detail and suggestion and exits 2; `[ ok ]` with a valid identity (AC 21)
Proof: run local | test_doctor_fails_without_identity PASSED
Proof: run local | test_doctor_ok_with_identity PASSED
Red: base add3c9b, Linux: `test_doctor_fails_without_identity` and `test_doctor_ok_with_identity` failed.

**C22** - Unconfigured privacy gates are `[FAIL]` and set exit 2; configured ones are `[ ok ]` and never print project names (AC 22)
Proof: run local | test_privacy_gates_count_in_exit_code PASSED
Proof: `python3 -m pytest tests/doctor/test_checks_privacy_gates.py -v`
Red: base add3c9b, Linux: `test_privacy_gates_count_in_exit_code` and the tests in `tests/doctor/test_checks_privacy_gates.py` failed (warn or ok where fail or the new text is expected).

**C23** - Each refusal updates the record once per door 4; an F0.2 record reads as `spool_not_ignored`; doctor shows the door 4 line and suggestion (AC 23)
Proof: run local | test_identity_refusal_is_recorded PASSED
Proof: run local | test_f02_file_without_new_keys_is_seeded PASSED
Proof: run local | test_doctor_and_status_read_an_f02_file PASSED
Proof: run local | test_f02_refusal_keeps_its_last_dir PASSED
Proof: run local | test_backstop_raises_without_recording PASSED
Proof: run local | test_two_refusals_in_a_row_count_two PASSED
Proof: run local | test_suggestion_follows_last_code PASSED
Proof: run local | test_two_writers_use_distinct_temp_files PASSED
Red: base add3c9b, Linux: `test_doctor_and_status_read_an_f02_file`, `test_f02_refusal_keeps_its_last_dir`, `test_each_refusal_updates_the_record` and the new strings in `tests/doctor/test_check_spool_refusals.py` failed. Absence only (stub): the tests that call `require_identity` directly. Not counted: `test_backstop_raises_without_recording` (name resolution error). Guards passing on base: `test_unwritable_record_does_not_change_the_refusal`, `test_failed_record_replace_leaves_no_temp_file`. The plan's "no record exists" no longer applies at add3c9b.

**C24** - `status` prints the identity line then the refusal line before any store query (AC 24)
Proof: run local | test_status_first_lines PASSED
Red: base add3c9b, Linux: `test_status_first_lines[declared]` and the two tests in `tests/cli/test_status_spool_refusals.py` failed. `[missing]` and `[invalid]` are absence only (stub).

### S5 - migration

**C25** - `bootstrap --identity` on a database with rows changes no row and opens no connection (AC 25)
Proof: run pg | test_bootstrap_identity_touches_no_data PASSED
Red: base add3c9b, Linux, real Postgres: failed after seeding, `No such option: --identity`. The no-connection and unchanged-data assertions cannot be reached on base.

**C26** - Refused, then declared, `activity backfill` stores the fixture transcript's events (AC 26)
Proof: run pg | test_skipped_then_declared_backfills_activity PASSED
Red: base add3c9b, Linux, real Postgres: backfill without identity exited 0 and imported; the later steps were not reached.

**C27** - An autouse fixture isolates and seeds an identity for every test, `no_identity` removes it, and the full suite is green (AC 27)
Proof: `test "$(grep -c 'def no_identity' tests/conftest.py)" = 1`
Red: static: `grep -c 'def no_identity' tests/conftest.py` is 0 at base (the red runs use this PR's conftest, so they cannot show it). Full suite on 71b7149: run 46278582621.

### S6 - no spool on refusal, fixed places

**C28** - A refused save, drain or ingest creates, moves and quarantines no spool file (AC 28)
Proof: run local | test_save_with_spool_reraises PASSED
Proof: run local | test_drain_refuses_without_quarantine PASSED
Proof: run local | test_ingest_events_refuses_before_spool PASSED
Red: base add3c9b, Linux: `test_drain_refuses_without_quarantine` and `test_ingest_events_refuses_before_spool` failed (nothing raised). `test_save_with_spool_reraises` is absence only (stub).

**C29** - The four hook call sites sit where AC 29 places them, per its three examples (AC 29)
Proof: run local | test_call_sites PASSED
Red: base add3c9b, Linux: `test_call_sites` failed in 4 cases. Guard passing on base: `[skip variable]`.

**C30** - Flag-dependent commands: dry runs, `collect` and `session --ctx` work; the write forms exit 1 (AC 30)
Proof: run local | test_flag_dependent_commands PASSED
Red: base add3c9b, Linux: the 3 refusing cases of `test_flag_dependent_commands` failed. Guards passing on base: the 4 allowed cases.

**C31** - `doctor --ci` lists `capture.identity` and both privacy gates with status `fail`, and `capture.spool_refusals`, version `1`; human doctor exits 2 (AC 31; JSON value amended by the owner on 2026-11-29: the schema-v1 lowercase values stay)
Proof: run local | test_ci_json_lists_identity_and_gates PASSED
Red: base add3c9b, Linux: `test_ci_json_lists_identity_and_gates` failed (no `capture.identity`).

**C32** - `is_restricted` uses the override, else `resolve_gates()` per call; never raises; no `client-a` fallback (AC 32)
Proof: run local | test_without_the_variable_the_identity_gate_decides PASSED
Proof: run local | test_an_empty_variable_falls_back_to_the_identity_gate PASSED
Proof: run local | test_is_restricted_gate_cases PASSED
Proof: run local | test_the_restricted_tree_comes_from_the_environment PASSED
Proof: run local | test_a_tilde_in_the_variable_means_the_home_directory PASSED
Red: base add3c9b, Linux: `test_without_the_variable_the_identity_gate_decides` (`~/dev/client-a` still restricted), `test_an_empty_variable_falls_back_to_the_identity_gate` and `test_is_restricted_never_raises` (ValueError) failed. Not counted: `test_is_restricted_gate_cases` (test artefact on base). Guards passing on base: `test_the_restricted_tree_comes_from_the_environment`, `test_a_tilde_in_the_variable_means_the_home_directory`.

**C33** - README and SETUP each carry the declaration line once; `.env.example` has no `client-a` (AC 33)
Proof: `test "$(grep -c 'axon bootstrap --identity' README.md)" = 1 && test "$(grep -c 'axon bootstrap --identity' SETUP.md)" = 1 && ! grep -q client-a .env.example`
Red: static: base prints 0, 0 and 3.

**C34** - `compact-hook` stores and spools nothing for a restricted session or a failing check, with the exact line; others are saved (AC 34)
Proof: run local | test_restricted_compact_is_skipped PASSED
Proof: run local | test_check_error_fails_closed PASSED
Proof: run local | test_unrestricted_compact_is_saved PASSED
Red: base add3c9b, Linux: `test_restricted_compact_is_skipped` and `test_check_error_fails_closed` failed (the summary save was reached). Guard passing on base: `test_unrestricted_compact_is_saved`.

**C35** - An unwritable record keeps one stderr line and exit 0; a missing parent is created (AC 35)
Proof: run local | test_unwritable_record_keeps_one_line PASSED
Proof: run local | test_missing_parent_dir_is_created PASSED
Red: base add3c9b, Linux: `test_unwritable_record_keeps_one_line` and `test_missing_parent_dir_is_created` failed (no refusal line, no record).

**C36** - Backslash and quote values round-trip through `tomllib`; control characters exit 2 and write nothing (AC 36)
Proof: run local | test_round_trip_with_backslash_and_quote PASSED
Proof: run local | test_control_character_is_rejected PASSED
Red: absence only: `test_round_trip_with_backslash_and_quote` and `test_control_character_is_rejected` hit the stub (`no writer at base`).

**C37** - `session save` stores and spools nothing for a restricted transcript or a failing check (AC 37)
Proof: run local | test_restricted_transcript_is_skipped PASSED
Proof: run local | test_check_error_fails_closed PASSED
Proof: run local | test_unrestricted_transcript_is_saved PASSED
Red: base add3c9b, Linux: `test_restricted_transcript_is_skipped` and `test_check_error_fails_closed` failed (the session save was reached). Guard passing on base: `test_unrestricted_transcript_is_saved`.

**C38** - A corrupt record shows the doctor and status lines, raises nothing, and the next capture refusal rewrites it (AC 38)
Proof: run local | test_corrupt_record_is_shown_and_rewritten PASSED
Red: base add3c9b, Linux: `test_corrupt_record_is_shown_and_rewritten` and `test_corrupt_record_is_reported_and_rewritten` failed on the doctor line; the status and rewrite assertions were not reached.

## Red evidence (Linux)

Existing CI workflow, unchanged, job `pytest (full suite)`, command `python3 -m pytest -q`, ubuntu runner, Python 3.11.18, Postgres through testcontainers. Throwaway draft pull requests, closed unmerged.

| Run | Content | Result |
| --- | --- | --- |
| 46279159240 (commit 9478e6e5) | base add3c9b + the 29 test files of 71b7149 + stub + C15 variant | 215 failed, 1704 passed, 3 skipped |
| 46276536834 (commit 4be6e748) | base add3c9b + the 29 test files of 9714293 + stub + C16 variant | 205 failed, 1704 passed, 3 skipped |
| 46276543548 (commit 4b1b49f8) | 9714293 + deliberate break 1 (C20) | 1 failed, 1911 passed, 3 skipped |
| 46279153930 (commit 2c98c758) | 71b7149 + deliberate break 2 (C20) | 3 failed, 1919 passed, 3 skipped |
| 46279163010 (commit 3eedd98d) | 9714293 + `test_import_gate.py` and `test_gates.py` of 71b7149 (A-E) | 11 failed, 1911 passed, 3 skipped |
| 46278582621 | head 71b7149, merged into master 55957bef | 1922 passed, 3 skipped |

No head production code was applied to the base runs. One file was added under `src`: a behaviour-free stub `src/axon/identity.py`, which the base does not have (SHA-256 `68cc3acb49a49a03f3b47d8c2c2ecb02eeaf1584a349f97b646b9f01229a042b`): `require_identity` returns None, `identity_path` returns the null device, `resolve_gates` and `format_identity` raise NotImplementedError.

Full-suite job log SHA-256, in table order: `54965305c424bd2e8c3e4c3b3eee1fa6f1453623eae0ae14e177bf042bdb178f`, `bf08a012adbc6d8a2be3785c6c79a2aed76a94b5fbf628c9fede1fc4c6ddec7f`, `d0ec1d6d4a0c0a9028899f5ab8a402bb8168406c3230f082ef7b573d8ade28fe`, `e66de390954c857e0745b907958e01f5f54d643aa6dac8b2a654f4a6d85cae95`, `d57fe65a310f8463c2f35db68350759c6c46fc491b1726e91bcbe896158f8825`, `c21d6008cd09e0844df493d9955a572fc3dd55bdf86bb702abb487b539e025c9`.

The 215 base failures: 140 for base behaviour (including the C15 variant), 55 against the stub only, 10 invalid (test artefact or environment), 10 new A-E tests that fail by exception and are not their red.

Already passing on base, 65 tests in the overlay files: `test_import_gate.py` (9 earlier tests and `test_declared_none_imports[file]`), `test_importer.py` (16), `test_spool_refusal_record.py` (2), the scanner self-tests (13), the MCP read tools (7), `test_ctx_work_denial_comes_first` (2), `test_get_adrs_ignores_the_restricted_root_gate`, `test_reads_without_identity` (5), `test_flag_dependent_commands` (4), `test_call_sites[skip variable]`, `test_init_is_silent_with_identity`, `test_unrestricted_compact_is_saved`, `test_unrestricted_transcript_is_saved`, and `test_a_valid_file_is_accepted` (stub only).

## Unresolvable paths (A-E)

Owner decision of 2026-11-29 (fix in this PR). No plan criterion changes.

Rule: while a restricted root is named (`AXON_RESTRICTED_ROOT` or the identity file, any value but `"none"`), a cwd or workspace whose resolution raises ValueError (UnicodeEncodeError included) or RuntimeError counts as restricted, wherever it appears to point.

- A: a symlink loop (raises on Python 3.11 and 3.12).
- B: a path with a NUL character.
- C: a path with a lone surrogate.
- D: `activity import` with a recorded workspace as in A, B or C.
- E: `activity import --workspace '~<unknown user>/...'` for a session of unknown workspace.

Effect: transcript import and backfill and `activity import` skip the session as `restricted cwd`; SessionEnd runs no step, and `compact-hook` and `session save` skip (through `transcript_is_restricted`, which also gets the payload cwd); `activity run` uses the same check.

Unchanged: an OSError from path resolution still counts as not restricted; with `"none"` or no root named nothing is restricted; a resolvable cwd with an unresolvable root does not match (capture is refused first, C15).

Red before the fix (run 46279163010, pre-fix head 9714293): all cases failed. Nine of the 11 failures are the assertion itself (`None == 'restricted cwd'`, and `False is True` in `test_is_restricted_never_raises`): A (3 tests), B and C (later line and recorded workspace), E and `test_is_restricted_never_raises`; D is the three recorded-workspace tests among these. B and C on the first line failed by a parser exception, so they do not show the fail-open behaviour. The transcript tests stopped at their first assertion, so the `transcript_is_restricted` assertion was not seen failing. Base add3c9b is not the red for A-E: there these tests fail with exceptions.

Head: run 46278582621, 10 new tests counted in 1922 passed, 3 skipped.

Not covered by a test: D and E through the CLI; SessionEnd, `compact-hook` and `session save` with these inputs end to end; an unresolvable cwd with `"none"` or no root; the OSError branch; Python 3.12 or later (only the 3.11 job runs these files).

## Limits of this evidence

- Absence only: C2, C13, C36, and parts of C6, C15, C18, C23, C24, C28.
- Static only: C27, C33.
- Variant only, not in this PR and not run on the head: C15, C16.
- Partial: assertions after the first failure were not reached (C8, C9, C10, C25, C26, C38).
- Older head: run 46276536834 (C16 variant) and break 1 of C20 used 9714293. Between 9714293 and 71b7149 the policy gate and its test did not change.
- Invalid base failures, not counted: the PR's C16 test, 6 `test_is_restricted_gate_cases`, `record_evidence_link`, `test_backstop_raises_without_recording`, `test_plain_bootstrap_still_needs_engine_and_vault`.
- `-q` names no passing or skipped test. Passing names are inferred from a local collection list minus the failures; on the head CI shows totals only, so "no new test was skipped" is an inference from an unchanged skip count.
- Linux only, by owner decision of 2026-11-29 for C2, Door 2, C25 and C27: compatibility branches are kept, no macOS or Windows guarantee is claimed.
- The runs used ordinary public runners without network isolation. Run logs on GitHub expire under its retention setting.
- Independent acceptance is not part of this record.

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
