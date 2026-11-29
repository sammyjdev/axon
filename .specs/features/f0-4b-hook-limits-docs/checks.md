# F0.4b hook capture limits docs checks

Build: none - tracked Markdown only, no code changes
Plan: `.specs/features/f0-4b-hook-limits-docs/plan.md`

4 checks in 3 slices · 0 one-way doors · 0 open, of which 0 block

Check ids are the plan's criterion numbers. Tests: atdd; the proofs are the plan's Verify commands, no test file is added (AC 4 allows none). Red is each proof run before its edit.

## Checks

### S1 - the documents say what is not covered

**C1** - `README.md` and `SETUP.md` each hold P1 once and the old paragraph 0 times (AC 1)
Proof: `for f in README.md SETUP.md; do test "$(grep -cF 'except in the two cases named in the next paragraph' $f)" = 1 && test "$(grep -cF 'its git hooks capture nothing at all' $f)" = 1 && test "$(grep -cF 'from any folder or linked worktree. A separate clone' $f)" = 0 || exit 1; done`
Red: first count 0 and third count 1 in both files.

**C2** - `README.md` and `SETUP.md` each hold P2 and P3 once, as the two paragraphs right after P1, in order (AC 2)
Proof: `for f in README.md SETUP.md; do test "$(grep -cF 'Commits can still be captured in two setups' $f)" = 1 && test "$(grep -cF 'Git hooks need git 2.36 or later' $f)" = 1 && test "$(grep -cF 'can also still be captured after git carries it' $f)" = 1 && grep -A2 -F 'except in the two cases named in the next paragraph' $f | tail -1 | grep -qF 'Commits can still be captured in two setups' && grep -A2 -F 'Commits can still be captured in two setups' $f | tail -1 | grep -qF 'can also still be captured after git carries it' || exit 1; done`
Red: all three counts 0 in both files.

### S2 - criterion 34 states the limits

**C3** - Criterion 34 carries E1, E2 and E3 (AC 3)
Proof: `f=.specs/features/f0-4b-privacy-gaps/plan.md; test "$(grep -cF 'except in the cases of the Known limits bullet below' $f)" = 1 && test "$(grep -cF 'Known limits (accepted; they override' $f)" = 1 && test "$(grep -F 'Git hooks need git 2.36 or later' $f | wc -l)" -ge 1 && test "$(grep -F 'can also still be captured after git carries it' $f | wc -l)" -ge 1`
Red: first two counts 0.

### S3 - nothing else changes

**C4** - Only the 3 files change outside this feature's folder, the F0.4b C17 and C34 greps still print 1, CI is green on the head (AC 4)
Proof: `test "$(git diff --name-only origin/master...HEAD | grep -v '^\.specs/features/f0-4b-hook-limits-docs/' | LC_ALL=C sort | tr '\n' ' ')" = ".specs/features/f0-4b-privacy-gaps/plan.md README.md SETUP.md " && for f in README.md SETUP.md; do for s in DENY_RESTRICTED_TREE_WRITE 'There is no override' 'never by which files were opened' 'Old conversations are judged' 'its git hooks capture nothing at all'; do test "$(grep -c "$s" $f)" = 1 || exit 1; done; done && test "$(grep -c AXON_SESSION_ROOT SETUP.md)" = 1`
Red: not applicable before the change (plan, AC 4); scope guard, owned by the diff review. CI is read from the pull request's run.

## Coverage

| Set (size) | Member -> proof | Unproven |
| --- | --- | --- |
| acceptance criteria (4) | `1` C1 · `2` C2 · `3` C3 · `4` C4 | - |
| limits (4) | `a` C3 · `b` C3 · `c` C3 · `d` C3 | - |
| documents (3) | `README.md` C1, C2 · `SETUP.md` C1, C2 · F0.4b `plan.md` C3 | - |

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

- **Settled mid-build:** branch is `dev/f0-4b-hook-limits-docs` as the dispatch names it, not the plan's proposed `docs/f0-4b-hook-limits`
- **Dispatched:** none
- **Boundary:** C1-C4 closed at the pull request's head
- **Abandoned:** none
