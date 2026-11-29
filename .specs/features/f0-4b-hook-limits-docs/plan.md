# F0.4b follow-up: state the hook capture limits and the git 2.36 minimum

**Approved**: 2026-11-29 - Sammy (via Otto, 64adee6b-0459-4380-a584-564db599543d) - user: "Aprovar (Recomendado)" - "Jay abre um PR só de documentação. Aprovar este plano cobre os quatro limites."

- What: plan r3, docs and spec text only, no behaviour change. Chain 20261126-axon-competitive; Otto 11c8aee3. Owner: Pietro. r3 (Otto 68dcb5b9) folds the 4 low findings of Vera `plan-hook-limits-docs-r2.md` (339c12c8). r2 (Otto 30eb0ac3) added the fourth limit, commits carried out of the restricted root, on Otto's relay that Sammy accepted it with the others on 2026-11-29, "os limites vão para a documentação depois"; it is not verified that the question Sammy answered showed the fourth limit, so approving this plan is what covers it. r2 kept as `plan.r2-2f233deb.md`, diff `rev2-to-rev3.diff`.
- Repo: `sammyjdev/axon`. Base: `master` `096c0ef9727c3b245419150accbeea712eb1af6a` (#244 and #250 merged). Proposed branch: `docs/f0-4b-hook-limits`. Draft PR; merge is Sammy's.
- Complexity: low - one paragraph edited and two added in two documents, and three text edits in one spec file.
- Flags: none - no code, test, schema, CI or deploy change; it records limits that exist on `master` and changes no check.
- Builder: Jay (low, no flag). Reviewers: Vera (plan); Rita (PR).
- Tests: atdd - recorded decision: Vera `Shared/evidence/vera-f0-4b-privacy-gaps/delta-acceptance-e0d2d35.md` (sha256 7b46ab8a9f08db1250c116945d8f34c3c12aa48548b443b39ab1e21dacb46911), section 8.3, row "Docs and plan".
- Estimate (agent hours): Jay 0.5-1 h, unmeasured; review and CI waiting excluded.

## Problem

`README.md` and `SETUP.md` say that a repository holding the restricted root has git hooks that "capture nothing at all", and criterion 34 of F0.4b says every such event is skipped. Both are wrong for a `--separate-git-dir` repository used from elsewhere with `--git-dir`, and for a worktree moved with `mv`. Neither document says that the hooks need git 2.36: on an older git with a restricted root set, every hook capture is skipped. Nor do they say that a commit made inside the root can still be captured after git carries it outside. A reader who trusts the text would believe client commits cannot be stored in those cases.

When this ships, the two documents and criterion 34 say what is not covered and which git is needed. AXON behaves exactly as before.

## Shape

1. `README.md` (exists) and `SETUP.md` (exists): the hook paragraph is replaced and two paragraphs follow it.
2. `.specs/features/f0-4b-privacy-gaps/plan.md` (exists): criterion 34 gains the exception, a limits bullet and the new pinned paragraphs.
3. out: no file under `src/`, `tests/` or `.github/` changes.

```mermaid
flowchart LR
    A["1. README.md (exists), SETUP.md (exists)"] --> C["3. out: text matches behaviour"]
    B["2. .specs/features/f0-4b-privacy-gaps/plan.md (exists)"] --> C
```

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | nothing; no verdict, message or counter changes |
| stored data | nothing to migrate |
| readers | people reading the install docs and the F0.4b spec; the greps of F0.4b C17 and C34 still print 1 |

Data: none - documentation only.

## Surface

None - nothing consumed outside changes.

## Landing

None - tracked Markdown only; `git revert` restores it.

- Nothing in this change is hard to reverse

## Exact text

P1 replaces the paragraph that starts `If a git repository contains the restricted root` (`README.md`; `SETUP.md` keeps its 3-space indent):

```text
If a git repository contains the restricted root (in its main folder or in a worktree), its git hooks capture nothing at all: every commit, pull and rebase is skipped, from any folder or linked worktree, except in the two cases named in the next paragraph. A separate clone kept elsewhere is another repository and is captured.
```

P2 is a new paragraph right after P1, with one blank line on each side:

```text
Commits can still be captured in two setups: a repository made with --separate-git-dir whose main folder holds the restricted root, used from another folder with --git-dir or GIT_DIR; and a worktree moved with mv, not git worktree move, so that it now holds the restricted root. In the second, commits made in the repository's other folders are captured until git worktree repair, run with the new path, records the move; run it before git prunes the old record (git gc does so after 3 months by default), because after that the repair fails and those commits are still captured. Git hooks need git 2.36 or later: on an older git with a restricted root set, every hook capture on the machine is skipped as unclear.
```

P3 is a new paragraph right after P2, with one blank line on each side:

```text
A commit made inside the restricted root can also still be captured after git carries it to a repository outside, by pull, merge, rebase or cherry-pick: for example when a clone kept elsewhere pulls it, or when a branch committed in a worktree kept inside the root is merged in an outside folder. Hooks judge where they run, not where a commit was first made.
```

In `.specs/features/f0-4b-privacy-gaps/plan.md`, criterion 34:

E1. Replace `linked worktrees placed elsewhere included; IF those working trees cannot be listed or compared` with:

```text
linked worktrees placed elsewhere included, except in the cases of the Known limits bullet below; IF those working trees cannot be listed or compared
```

E2. Insert this bullet right before the bullet that starts `Accepted cost`:

```text
    - Known limits (accepted; they override this criterion's SHALL; found by Vera, `delta-acceptance-e0d2d35.md` sections 4 and 8): (a) a `--separate-git-dir` repository whose main folder holds T, with `core.worktree` unset, used from another folder through `--git-dir` or `GIT_DIR` without `--work-tree` naming the main folder: `git worktree list` names only the git directory and the hook is not in a linked worktree, so the main folder is never compared and the commit is captured (this needs AXON hooks already inside that git directory; `axon install-hooks` cannot create them when `.git` is a file); (b) a linked worktree moved with `mv` so that it now holds T: git still lists the old path, so commits made in the repository's other folders are captured until `git worktree repair <new path>` records the move; once git has pruned the old record (`git worktree prune`, or `git gc` after 3 months by default) that repair fails and they stay captured (a commit in the moved worktree is judged by its own folder and skipped); (c) git older than 2.36 has no `git worktree list -z`: with a restricted root set, every hook event not already `IN`, in every repository, is skipped as `unclear (git_failed)`, so nothing leaks, and neither this criterion's nor criterion 6's capture as before holds there; (d) a commit made inside T can still be captured after git carries it to a repository outside by pull, merge, rebase or cherry-pick: a separate clone elsewhere that pulls it, a merge, cherry-pick or rebase run in an outside folder of a branch committed in a linked worktree kept inside T (of a repository with no working tree containing T), or commits of a repository or clone inside T pulled into one outside. A hook judges where it runs and its repository, never where a commit was first made; cloning alone runs no capture handler. git 2.36 is the minimum for the hooks; with `restricted_root = "none"` no git call is added.
```

E3. In the bullet that pins the docs paragraph, replace ``as its own paragraph right after criterion 17's first line, `<old paragraph>` `` with: as its own paragraph right after criterion 17's first line, then the full P1 in backticks, then `, and then, as the next two paragraphs,` and the full P2 and P3 in backticks joined by `and`. The rest of that bullet is unchanged.

## Criteria

### S1: the documents say what is not covered (P1)

**Acceptance Criteria**

1. WHEN this change merges THEN `README.md` and `SETUP.md` SHALL each contain P1 exactly 1 time, in place of the old paragraph, which SHALL appear 0 times
   - Verify: `for f in README.md SETUP.md; do test "$(grep -cF 'except in the two cases named in the next paragraph' $f)" = 1 && test "$(grep -cF 'its git hooks capture nothing at all' $f)" = 1 && test "$(grep -cF 'from any folder or linked worktree. A separate clone' $f)" = 0 || exit 1; done`, and the paragraph compared by eye with P1.
   - Red at 096c0ef9: the first grep prints `0` and the third prints `1` in both files.
2. WHEN this change merges THEN `README.md` and `SETUP.md` SHALL each contain P2 and P3 exactly 1 time each, as the two paragraphs right after P1, in that order
   - Verify: `for f in README.md SETUP.md; do test "$(grep -cF 'Commits can still be captured in two setups' $f)" = 1 && test "$(grep -cF 'Git hooks need git 2.36 or later' $f)" = 1 && test "$(grep -cF 'can also still be captured after git carries it' $f)" = 1 && grep -A2 -F 'except in the two cases named in the next paragraph' $f | tail -1 | grep -qF 'Commits can still be captured in two setups' && grep -A2 -F 'Commits can still be captured in two setups' $f | tail -1 | grep -qF 'can also still be captured after git carries it' || exit 1; done`
   - Red at 096c0ef9: all three counts are `0` in both files.

### S2: criterion 34 states the limits (P1)

**Acceptance Criteria**

3. WHEN this change merges THEN criterion 34 of `.specs/features/f0-4b-privacy-gaps/plan.md` SHALL carry edits E1, E2 and E3: the exception in its SHALL, 1 `Known limits` bullet with cases (a), (b), (c) and (d), and the paragraphs P1, P2 and P3 as the pinned docs text
   - Verify: `f=.specs/features/f0-4b-privacy-gaps/plan.md; test "$(grep -cF 'except in the cases of the Known limits bullet below' $f)" = 1 && test "$(grep -cF 'Known limits (accepted; they override' $f)" = 1 && test "$(grep -F 'Git hooks need git 2.36 or later' $f | wc -l)" -ge 1 && test "$(grep -F 'can also still be captured after git carries it' $f | wc -l)" -ge 1`, and the three edits compared with this plan in the diff.
   - Red at 096c0ef9: the first two counts are `0`.

### S3: nothing else changes (P1)

**Acceptance Criteria**

4. WHEN the PR is ready for review THEN it SHALL change 0 files under `src/`, `tests/` and `.github/`, and outside this follow-up's own `.specs/features/f0-4b-hook-limits-docs/` folder it SHALL change exactly 3 files: `README.md`, `SETUP.md` and `.specs/features/f0-4b-privacy-gaps/plan.md`; the greps of F0.4b C17 and C34 SHALL still print `1`; CI SHALL be green on the head
   - Verify: `git diff --name-only origin/master...HEAD`; `for f in README.md SETUP.md; do for s in DENY_RESTRICTED_TREE_WRITE 'There is no override' 'never by which files were opened' 'Old conversations are judged' 'its git hooks capture nothing at all'; do test "$(grep -c "$s" $f)" = 1 || exit 1; done; done`; `test "$(grep -c AXON_SESSION_ROOT SETUP.md)" = 1`; the PR's CI run.
   - Red: not applicable before the change; this is a scope guard, owned by Rita's review of the diff.

## Dependencies

- #250 is merged (096c0ef9). No other change has to land first.

## Out of scope

| Excluded | Why |
| --- | --- |
| Fixing any of the four limits or the old-git skip | behaviour change; left to the documents, and approving this plan covers all four limits |
| Editing the Shared F0.4b plan r13 | it stays the record of what #250 was built from; this plan holds the change |
| F0.4b `checks.md` | its C34 proofs stay true |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| Where the minimum git version is written | the same P2 paragraph in both documents | it only matters with a restricted root set, which that text is about | n - Sammy, with this plan |

**Open questions:** none - all resolved or logged above.

## Gate

Command: `for f in README.md SETUP.md; do test "$(grep -cF 'Commits can still be captured in two setups' $f)" = 1 || exit 1; done`

The PR's CI jobs must also be green on the head.

## Sources

- Vera `delta-acceptance-e0d2d35.md` sha256 7b46ab8a..., sections 4, 5 and 8: the `--separate-git-dir` and `mv` cases confirmed with plain git on Windows 2.55 and by reading `identity.py`; the git 2.36 floor read in git's source; none run on Linux with AXON or on an old git. The carried-commit limit (section 4, P1-P3) is by reading only; at 096c0ef9 AXON handles only `commit` and `post-merge` (`git_event.py:287-290`).
- Code and docs at 096c0ef9: `src/axon/identity.py:506`, the two documents and the F0.4b spec.
- `git worktree repair` updating the listed path after `mv`, failing after `git worktree prune`, and `GIT_DIR` listing only the git directory like `--git-dir`: plain git 2.55 on Windows, 2026-11-29. The 3-month default of `git gc` is Vera's reading of git's source.
- Vera `plan-hook-limits-docs-r2.md` sha256 339c12c8..., findings 1-4.

## Revision 2 delta

From r1 (58ade65c). Plan text only: new paragraph P3, case (d) in the Known limits bullet, criteria 2 and 3 cover them, the matching Out of scope row removed. Criteria count unchanged (4); P1, P2, the file list, complexity, flags, builder and estimate unchanged.

## Revision 3 delta

From r2 (2f233deb). Plan text only: P2 reworded (finding 3, new first words, so the greps of criterion 2 and the Gate follow) and says when `repair` stops working (finding 1); P3 and case (d) name rebase and cherry-pick (finding 2); cases (a) and (b) follow; the fourth limit's record is corrected (finding 4). Criteria count, file list, complexity, flags, builder and estimate unchanged.
