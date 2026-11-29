# F0.4b hook capture limits docs checks

Build: none - tracked Markdown only, no code changes
Plan: `.specs/features/f0-4b-hook-limits-docs/plan.md`

5 checks in 3 slices · 0 one-way doors · 0 open, of which 0 block

Check ids are the plan's criterion numbers (r4). Tests: atdd; the proofs are the plan's Verify commands, no test file is added. Red is each proof run at 7bd9d37 before its edit.

## Checks

### S1 - the documents promise no complete list

**C1** - `README.md` and `SETUP.md` each hold P1, P2 and P3 once, consecutive and in order (AC 1)
Proof: `for f in README.md SETUP.md; do test "$(grep -cF 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' $f)" = 1 && test "$(grep -cF 'they are not a complete list' $f)" = 1 && test "$(grep -cF 'Unusual git setups can still be captured' $f)" = 1 && test "$(grep -cF 'Do not use setups like these with the restricted root' $f)" = 1 && test "$(grep -cF 'Run that repair right away' $f)" = 1 && test "$(grep -cF 'Git hooks need git 2.36 or later' $f)" = 1 && test "$(grep -cF 'cherry-pick or commit --amend' $f)" = 1 && grep -A2 -F 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' $f | tail -1 | grep -qF 'Unusual git setups can still be captured' && grep -A2 -F 'Unusual git setups can still be captured' $f | tail -1 | grep -qF 'can also still be captured after git carries it' || exit 1; done`
Red: the first grep prints `0` in both files.

**C2** - None of the 6 closed-list phrases is left in the 4 files (AC 2)
Proof: `for f in README.md SETUP.md .specs/features/f0-4b-privacy-gaps/plan.md .specs/features/f0-4b-privacy-gaps/checks.md; do for s in 'capture nothing at all' 'two cases' 'two setups' 'captures nothing from git hooks' 'every git hook event' 'except in the cases of' ; do test "$(grep -cF "$s" $f)" = 0 || exit 1; done; done`
Red: each of the 6 phrases occurs in at least 1 of the 4 files.

### S2 - criterion 34 states the limits and who accepted them

**C3** - Criterion 34 carries E1-E5: one Known limits bullet with (a)-(d), who accepted and the recommendation (AC 3)
Proof: `f=.specs/features/f0-4b-privacy-gaps/plan.md; for s in '(a) git directory outside the main folder, or bare' '(b) a linked worktree moved with' '(c) git older than 2.36' '(d) a commit made inside T can still be captured' 'Known limits (examples, not a complete list' 'Texto não exaustivo (Recomendado)' 'Do not use unusual git setups with T' ; do test "$(grep -cF "$s" $f)" = 1 || exit 1; done`
Red: the first grep, for case (a), prints `0`.

**C4** - The F0.4b checks.md carries E6 and E7 (AC 4)
Proof: `f=.specs/features/f0-4b-privacy-gaps/checks.md; test "$(grep -cF 'in ordinary git setups, the git hook events' $f)" = 1 && test "$(grep -cF 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' $f)" = 1`
Red: both counts are `0`.

### S3 - nothing else changes

**C5** - Only the 4 files change outside this folder, the C17 and C34 greps print 1, CI green on the head (AC 5)
Proof: `for f in README.md SETUP.md; do for s in DENY_RESTRICTED_TREE_WRITE 'There is no override' 'never by which files were opened' 'Old conversations are judged' 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups'; do test "$(grep -c "$s" $f)" = 1 || exit 1; done; done; test "$(grep -c AXON_SESSION_ROOT SETUP.md)" = 1 && test "$(git diff --name-only origin/master...HEAD | grep -v '^.specs/features/f0-4b-hook-limits-docs/' | LC_ALL=C sort | tr '\n' ' ')" = ".specs/features/f0-4b-privacy-gaps/checks.md .specs/features/f0-4b-privacy-gaps/plan.md README.md SETUP.md "`
Red: the new C34 phrase counts `0`, and the file list lacks the F0.4b `checks.md`.

## Coverage

| Set (size) | Member -> proof | Unproven |
| --- | --- | --- |
| acceptance criteria (5) | `1` C1 · `2` C2 · `3` C3 · `4` C4 · `5` C5 | - |
| limits (4) | `a` C3 · `b` C3 · `c` C3 · `d` C3 | - |
| files (4) | `README.md` C1, C2 · `SETUP.md` C1, C2 · F0.4b `plan.md` C2, C3 · F0.4b `checks.md` C2, C4 | - |

## Swept

- validation: n/a - text only
- failure modes: n/a - text only
- idempotency: n/a - text only
- authorization: n/a - text only
- concurrency: n/a - text only
- data lifecycle: n/a - no data
- dependency failure: n/a - text only
- state transitions: n/a - text only
- observability: n/a - text only

## Handoff

- **Settled mid-build:** fix round r4 on PR #252; branch stays `dev/f0-4b-hook-limits-docs`
- **Dispatched:** none
- **Boundary:** C1-C5 closed at the pull request's head
- **Abandoned:** none
