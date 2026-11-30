# F0.4b restricted tree gaps checks

Build: `ruff check src`; `python3 -m compileall -q src`
Run local: `python3 -m pytest tests/identity/test_workspace_restricted.py tests/identity/test_containment.py tests/identity/test_gates.py tests/identity/test_privacy_skips.py tests/identity/test_mount_containment.py tests/hooks/test_git_event_restricted.py tests/hooks/test_capture_inventory.py tests/hooks/test_hook_stderr_visible.py tests/cli/test_note_adr_restricted.py tests/cli/test_seed_lessons_restricted.py tests/mcp/test_restricted_tree_through_protocol.py tests/mcp/test_session_root.py tests/observability/test_trace_redaction_under_tree.py tests/policy/test_tree_order.py tests/activity/test_transcript_containment.py tests/activity/test_transcript_worktree.py tests/activity/test_transcript_rescan.py -v`
Run ci: `python3 -m pytest tests/config/test_ci_mount_job.py -v`
Run native: `python3 -m pytest tests/identity/test_mount_containment_linux.py -v -rs`
Plan: `.specs/features/f0-4b-privacy-gaps/plan.md`

31 checks in 7 slices · 5 one-way doors · 0 open, of which 0 block

Check ids are the plan's criterion numbers (C23, C26 and C27 are retired; C34 was added by Sammy 2026-11-29). Tests: atdd. Linux only: `local` and `ci` are proven by the CI full-suite job of the pull request, `native` only by its job `mount-containment-native`. Red is taken on the tests-only commit, before any product code (plan, Order of the build). Vera's r12 low: C1's text lags the broken `.git` rule; the new rule (door 2) wins.

## Checks

### S1 - one rule for under the restricted tree

**C1** - `workspace_verdict` judges the location, its deepest directory, git top level and git common dir; `IN`, `UNCLEAR`, `OUT` per door 2, no git when the root is `none`, never raises (AC 1)
Proof: run local | test_rule PASSED
Proof: run local | test_clean_git_env PASSED
Proof: run local | test_both_git_callers_use_the_clean_env PASSED
Red: missing function.

**C18** - `containment` compares lexical and physical POSIX keys, `OUT` only with both proofs; `is_restricted` is the workspace verdict (AC 18)
Proof: run local | test_posix_aliases PASSED
Proof: run local | test_is_restricted_never_raises PASSED
Red: missing function; `is_restricted` False for `T/link`; one F0.4 assertion changed on purpose.

**C24** - Each of the cases (a)-(h) is `UNCLEAR` and refused on every write surface (AC 24)
Proof: run local | test_unclear_cases PASSED
Proof: run local | test_unclear_refuses_on_each_surface PASSED
Proof: run local | test_lone_surrogate_repo_is_refused_and_counted PASSED
Red: missing function; hooks and MCP capture.

### S2 - git hooks skip under the tree

**C2** - A commit under T is skipped with 1 stderr line, exit 0, nothing written, `git_commit.skipped` 1 (AC 2)
Proof: run local | test_commit_under_tree_is_skipped PASSED
Red: the draft is captured.

**C3** - A post-merge under T is skipped the same way, `git_post_merge.skipped` 1 (AC 3)
Proof: run local | test_post_merge_under_tree_is_skipped PASSED
Red: the draft is captured.

**C4** - A worktree outside T of a repo in T, or an inherited git variable into T, is skipped (AC 4)
Proof: run local | test_worktree_outside_tree_of_restricted_repo_is_skipped PASSED
Proof: run local | test_inherited_git_dir_under_tree_is_skipped PASSED
Red: the commit is captured.

**C5** - The check is the first statement of every handler; identity comes first; an internal error prints 1 unclear line and exits 0 (AC 5)
Proof: run local | test_order_shared_check_and_fail_closed PASSED
Red: no check, no skip line.

**C34** - A commit or merge run from a folder in T is skipped, and so are, in ordinary git setups, the git hook events of a repository with a working tree that contains T, linked worktrees included (limits in AC 34, examples only); unlistable working trees skip as unclear; another repository is captured (AC 34, added and changed by Sammy 2026-11-29)
Proof: run local | test_commit_from_restricted_subfolder_is_skipped PASSED
Proof: run local | test_repository_holding_tree_is_skipped PASSED
Proof: run local | test_later_rebase_of_skipped_commit_is_skipped PASSED
Proof: run local | test_unproven_worktrees_are_skipped PASSED
Proof: run local | test_other_repository_is_captured PASSED
Proof: `for f in SETUP.md README.md; do test "$(grep -c 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' $f)" = 1 || exit 1; done`
Red: the pull, rebase, alias, outside-folder and worktree commits are captured, the unproven cases capture and the grep count is 0; the subfolder and other-repository cases are guards.

**C6** - Outside T capture is as before (AC 6)
Proof: run local | test_outside_tree_is_captured PASSED
Red: guard, passes before; break: a rule that is True for every path.

**C7** - The inventory of capture handlers, callers and the 3 driver modules fails when it grows unchecked, and each driver skips under T (AC 7)
Proof: run local | test_handlers_call_the_shared_check PASSED
Proof: run local | test_the_inventory_follows_every_module PASSED
Proof: run local | test_no_outside_caller_of_handlers PASSED
Proof: run local | test_driver_modules_are_known PASSED
Proof: run local | test_each_driver_skips_under_tree PASSED
Red: (a), (d) fail; (b), (c) are guards, with a planted module as their break.

**C19** - The block and the wrapper keep stderr; the skip line reaches `git commit`; a reinstall drops the redirect (AC 19)
Proof: run local | test_skip_line_reaches_git_stderr PASSED
Proof: run local | test_husky_wrapper_keeps_stderr PASSED
Proof: run local | test_reinstall_drops_the_redirect PASSED
Red: `2>/dev/null` discards the line.

### S3 - note and adr add refuse under the tree

**C8** - `note` and `session note` exit 1 with the exact line, no store, 1 count (AC 8)
Proof: run local | test_note_refused_under_tree PASSED
Red: the note is saved.

**C9** - `adr add` exits 1 before any prompt (AC 9)
Proof: run local | test_adr_add_refused_before_prompts PASSED
Red: it prompts.

**C10** - Identity first, then the verdict, then the body; unclear refuses; outside saves (AC 10)
Proof: run local | test_order_unclear_and_outside PASSED
Red: no check.

### S4 - MCP write tools are denied under the tree

**C11** - Each of 8 write tools is denied `DENY_RESTRICTED_TREE_WRITE`, body not run, for T/repo and O/wt (AC 11)
Proof: run local | test_write_tools_denied_under_tree PASSED
Red: allowed.

**C12** - A path-like `repo` in T is denied after normalization; a bare name is allowed (AC 12)
Proof: run local | test_path_like_repo_under_tree_denied PASSED
Proof: run local | test_gate_and_tool_share_the_repo_reading PASSED
Red: allowed.

**C13** - The 8 read tools work and are never judged (AC 13)
Proof: run local | test_read_tools_work_under_tree PASSED
Red: guard, passes before; break: step 3 for reads.

**C14** - The policy order is ctx=work, identity, tree, destructive, with the counts of door 4 (AC 14)
Proof: run local | test_policy_order PASSED
Red: no `tree` argument.

**C15** - 8 write and 8 read tools are wrapped and every write passes `tree=` (AC 15)
Proof: run local | test_every_write_tool_passes_the_verdict PASSED
Red: called without `tree`.

**C20** - The session root rule of Q1-A, read once at start (AC 20)
Proof: run local | test_session_root_rule PASSED
Proof: run local | test_state_does_not_leak PASSED
Red: no session root.

**C21** - A non-`OUT` call leaves no path in its trace; an `OUT` call is unchanged (AC 21)
Proof: run local | test_denied_call_has_no_path PASSED
Proof: run local | test_allowed_call_unchanged PASSED
Red: `repo` verbatim.

**C25** - `seed-lessons` uses `_record_lesson_impl`; the MCP tool stays gated (AC 25)
Proof: run local | test_seed_without_session_root PASSED
Proof: run local | test_mcp_record_lesson_still_gated PASSED
Red: traced tool used.

### S5 - visible and documented

**C16** - Skips are counted in `privacy-skips.json` with fixed fields only; doctor and refusals unchanged; the status line is exact (AC 16)
Proof: run local | test_tree_skips_are_counted_not_refused PASSED
Proof: run local | test_status_line_exact PASSED
Red: no counter.

**C22** - A corrupt or unwritable record never adds output or allows capture; a rewrite makes it readable (AC 22)
Proof: run local | test_unwritable_and_corrupt_record PASSED
Proof: run local | test_corrupt_status_before_and_after_successful_rewrite PASSED
Proof: run local | test_corrupt_rewrite_failure_preserves_bytes PASSED
Red: no counter.

**C17** - `SETUP.md` and `README.md` each say what is refused under the tree, the conversation limit, the old-conversation limit and that there is no override; `SETUP.md` says how to set `AXON_SESSION_ROOT` (AC 17)
Proof: `for f in SETUP.md README.md; do test "$(grep -c 'DENY_RESTRICTED_TREE_WRITE' $f)" = 1 || exit 1; done`
Proof: `for f in SETUP.md README.md; do test "$(grep -c 'There is no override' $f)" = 1 || exit 1; done`
Proof: `for f in SETUP.md README.md; do test "$(grep -c 'never by which files were opened' $f)" = 1 || exit 1; done`
Proof: `for f in SETUP.md README.md; do test "$(grep -c 'Old conversations are judged' $f)" = 1 || exit 1; done`
Proof: `for f in SETUP.md; do test "$(grep -c 'AXON_SESSION_ROOT' $f)" = 1 || exit 1; done`
Red: every count is 0.

### S6 - Linux mount and name aliases fail closed

**C28** - `OUT` only with a complete, unchanged same-mount proof; each failure is `UNCLEAR` with its token; `none` reads nothing (AC 28)
Proof: run local | test_mount_evidence_cases PASSED
Proof: run local | test_mount_evidence_failures PASSED
Proof: run local | test_none_reads_no_mount_evidence PASSED
Proof: run local | test_no_out_verdict_cache PASSED
Red: `is_restricted` is False for the synthetic alias.

**C30** - Folded names, a shared directory identity or an unlisted filesystem type are `UNCLEAR` and refused (AC 30)
Proof: run local | test_name_and_filesystem_aliases PASSED
Proof: run local | test_name_alias_refused_on_each_surface PASSED
Red: `is_restricted` is False for the case variant.

**C29** - In a private mount namespace every surface refuses a bind alias of T/repo, and a disjoint same-mount control stays allowed (AC 29)
Proof: run native | test_bind_alias_denies_each_surface PASSED
Proof: run native | test_nested_alias_and_reverse_root PASSED
Proof: run native | test_disjoint_same_mount_control PASSED
Proof: run ci | test_the_mount_job_is_intact PASSED
Proof: run ci | test_each_weakening_is_seen PASSED
Red: 2 failed on assertions and 1 passed in `mount-containment-native` on the tests-only commit.

### S7 - transcripts use the same rules

**C31** - A later line's cwd is judged like the first on each transcript surface, once per scan (AC 31)
Proof: run local | test_later_line_on_each_surface PASSED
Proof: run local | test_one_scan_judges_each_cwd_once_and_keeps_nothing PASSED
Proof: run local | test_importer_has_no_second_path_comparison PASSED
Red: link, case and alias lines are imported (the loop is a guard).

**C32** - A worktree outside T of a repo in T is restricted on transcripts, `activity run` and `activity import` (AC 32)
Proof: run local | test_worktree_on_each_transcript_surface PASSED
Proof: run local | test_activity_run_refuses_worktree PASSED
Proof: run local | test_activity_import_skips_worktree PASSED
Proof: run local | test_git_failure_is_restricted PASSED
Proof: run local | test_broken_git_link_is_restricted PASSED
Proof: run local | test_outside_worktree_stays_allowed PASSED
Red: captured; the outside case is a guard.

**C33** - A transcript is judged again after its content is read and before it is stored (AC 33)
Proof: run local | test_line_appended_after_first_scan PASSED
Proof: run local | test_unchanged_transcript_is_stored PASSED
Red: the appended turn is stored.

## Red evidence (Linux, this pull request's CI)

| Run | Commit | Content | Result |
| --- | --- | --- | --- |
| 46296510369 | 378afa4 | job, setup step and probe on F0.4's merge efe0d7f1: the baseline | 1922 passed, 3 skipped; probe green |
| 46297545503 | 7df8faa | tests only | native: 2 failed on assertions, 1 passed; full suite: 348 failed, 1949 passed, 3 skipped, 3 deselected |
| 46298014863 | 50ff82e | first implementation | native: 3 passed; full suite: 4 failed (one product fault, two wrong patches in tests) |
| 46298549306 | aade72f | deliberate breaks, reverted in the next commit | native: 3 failed; full suite: 183 failed |
| 46301744220 | 45036b3 | fix round 1, tests only | full suite: 8 failed, 2301 passed, 3 skipped, 3 deselected; py3.11 and py3.12: 2 failed, 233 passed; native: 3 passed |
| 46304668206 | c8b2739 | criterion 34 changed, tests only | full suite: 12 failed, 2312 passed, 3 skipped, 3 deselected; py3.11 and py3.12: 12 failed, 238 passed; native: 3 passed |

- Every criterion but the guards was red on 7df8faa. The guards C6, C13, the outside cases of C32 and the control of C29 passed there and failed on aade72f; C7 (b) and (c) carry a planted module as their break. The 6 `outside` / `client name` cases of C10 were already red on 7df8faa (`assert 0 == 1`), on the in-tree half each appends: their outside assertions passed there and failed on aade72f. The C13 break on aade72f is half of the plan's: it computes the verdict for read tools but does not run policy step 3 for them.
- C1 and most of C18, C24 (a)-(e) and (h) are red by the missing function, as the plan states; C28 and C30 fail on behaviour (`is_restricted` is False), except `test_none_reads_no_mount_evidence` and the `OUT` and `IN` rows, which are red by the missing function.
- Contract test against the workflow of efe0d7f1 (local run): 2 failed, the first naming the missing job.
- C17: every count was 0 at efe0d7f1.
- Fix round 1, run 46301744220: C34 `commit` and `post-merge` captured silently (empty stderr); the two new `_CORRUPT` rows raised `TypeError`; `clean_git_env` and `_repo_place` did not exist; the lone surrogate raised `UnicodeEncodeError`. The outside cases of C34 passed (guard). The former inventory and job contract, run locally on the new planted cases, saw none of them.
- Criterion 34 changed, run 46304668206: the 8 cases of `test_repository_holding_tree_is_skipped` and the 3 of `test_unproven_worktrees_are_skipped` printed no `[axon]` line; the later rebase printed none. Each stops at that assertion, so the log shows no draft count. The guards (subfolder commit and merge, other repository) passed; the break of the latter was not run.
- Tests changed after their red: `test_note_refused_under_tree` no longer wants an empty stdout (`axon session` prints its own line); the C13, C15 and C25 tests patched the decorator instead of its module, so their red was taken again on aade72f.

## Fix round 1

Review 6104408984 (Rita F1-F6), Vera's final acceptance of 30d40b6 and Ines's job review. The red of the product changes is taken on a tests-only commit in this pull request's CI.

| Finding | Check and proof | Seen failing by |
| --- | --- | --- |
| Rita F1, subfolder commit | C34 | the tests-only commit |
| Rita F2, list or object in the record | C22, new rows of `_CORRUPT` | the tests-only commit |
| Rita F3, two readings of `repo` | C12, `test_gate_and_tool_share_the_repo_reading` | the tests-only commit |
| Rita F4, copied git environment | C1, the two `clean_git_env` tests | the tests-only commit |
| Vera 5, lone surrogate in `repo` | C24, `test_lone_surrogate_repo_is_refused_and_counted` | the tests-only commit |
| Rita F5 and Vera 1, inventory of one module | C7, `test_the_inventory_follows_every_module` | the former walk finds nothing in the planted modules (local run) |
| Rita F6 and Ines 1-2, job contract | C29, new weakenings of `test_each_weakening_is_seen` | the former `problems` accepts them (local run) |
| Vera 4, loose stdout | C8, exact stdout per command | guard: not seen failing |

## Fix round 2

Vera's delta acceptance of f77e4d4 (N1, section 8) and Sammy's answer under the plan's `Approved` lines; criterion 34 only.

| Finding | Check and proof | Seen failing by |
| --- | --- | --- |
| Vera N1, pull, rebase, alias, replay and outside commits captured | C34 | run 46304668206 |

## Coverage

| Set (size) | Member -> proof | Unproven |
| --- | --- | --- |
| acceptance criteria (31) | `1` C1 · `2` C2 · `3` C3 · `4` C4 · `5` C5 · `6` C6 · `7` C7 · `8` C8 · `9` C9 · `10` C10 · `11` C11 · `12` C12 · `13` C13 · `14` C14 · `15` C15 · `16` C16 · `17` C17 · `18` C18 · `19` C19 · `20` C20 · `21` C21 · `22` C22 · `24` C24 · `25` C25 · `28` C28 · `29` C29 · `30` C30 · `31` C31 · `32` C32 · `33` C33 · `34` C34 | - |
| one-way doors (5) | `containment` C18, C24, C28, C30 · `workspace verdict` C1, C32 · `hook check` C2, C5, C19 · `outputs and counter` C16, C22 · `MCP verdict and order` C11, C14, C20 | - |
| capture surfaces (6) | `git commit` C2, C34 · `git post-merge` C3, C34 · `note` C8 · `session note` C8 · `adr add` C9 · `MCP write` C11 | - |
| MCP tools (16) | C11, C13, table-driven over all 16 | - |
| transcript surfaces (6) | `transcript_is_restricted` C31 · `import_transcript` C31 · `activity backfill` C31 · `compact-hook` C31 · `session save` C31 · `run_session_end` C31 | - |
| activity commands (2) | `activity run` C32 · `activity import` C32 | - |
| reason tokens (6) | `mount_separate` C28 · `mount_below` C28 · `mount_evidence` C28 · `mount_changed` C28 · `filesystem_type` C30 · `name_alias` C30 | - |
| unclear cases of AC 24 (8) | `a` C24 · `b` C24 · `c` C24 · `d` C24 · `e` C24 · `f` C28 · `g` C30 · `h` C24 | - |

## Swept

- validation: C12, C18, C24
- failure modes: C5, C10, C22, C28
- idempotency: C19
- authorization: C11, C14, C20
- concurrency: C28, C33
- data lifecycle: n/a - no stored row or schema changes; limits 3a and 3b of the plan are accepted by Sammy
- dependency failure: C1, C32
- state transitions: C14, C20
- observability: C16, C19, C21, C22

## Handoff

- **Settled mid-build:** four differences from the plan's text: `..` after a link is also judged as the kernel reads it; the hook's git calls drop stderr and its logger sits under `axon`; `activity run` reads the default workspace at call time; any allowlisted value holding `/` is hashed on a call that is not `OUT`
- **Dispatched:** none
- **Boundary:** C1-C22, C24, C25, C28-C34 closed at the pull request's head
- **Abandoned:** none
