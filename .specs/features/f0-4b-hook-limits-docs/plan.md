# F0.4b follow-up: state the hook capture limits, as examples, and the git 2.36 minimum

**Approved**: 2026-11-29 - Sammy (via Otto, f419e83a-9b46-4c94-8728-dacbdda2d667) - user: "Texto não exaustivo (Recomendado)" - "A documentação passa a dizer que arranjos git incomuns (com esses como exemplos) e commits levados para fora podem ser gravados, sem prometer lista completa, e recomenda não usar esses arranjos com a pasta restrita. Autorizo Pietro ajustar o plano, Jay corrigir o #252 (com os outros achados da Rita) e nova revisão. Sem mudar código."

- What: plan r4, docs and spec text only, no behaviour change. Chain 20261126-axon-competitive. Owner: Pietro. r4 (Otto 75d8b216) replaces the closed list of limits with examples that are not a complete list and fixes Rita's F1-F5 (`Shared/evidence/rita-f0-4b-hook-limits-docs/RESULT.md`, sha256 38ee5499a33ac46cec1a6b438c3ee9ed59b7fc6649e1c4862512fb2e9717f902). r3 kept as `plan.r3-ec425e89.md`, diff `rev3-to-rev4.diff`.
- Decision: Sammy, 2026-11-29, question card, answer "Texto não exaustivo (Recomendado)" - "A documentação passa a dizer que arranjos git incomuns (com esses como exemplos) e commits levados para fora podem ser gravados, sem prometer lista completa, e recomenda não usar esses arranjos com a pasta restrita. Autorizo Pietro ajustar o plano, Jay corrigir o #252 (com os outros achados da Rita) e nova revisão. Sem mudar código." Relayed by Otto 75d8b216-5090-429e-b30a-cd789fdde69b; the card was not independently seen. Earlier: r3 approved, "Aprovar (Recomendado)" (Otto 64adee6b-0459-4380-a584-564db599543d).
- Repo: `sammyjdev/axon`. PR #252, branch `dev/f0-4b-hook-limits-docs`, base `master` `096c0ef9727c3b245419150accbeea712eb1af6a`, head read `7bd9d37b83c7792955c15817f330640bc1d2ef24`. Draft; merge is Sammy's.
- Complexity: low - three paragraphs reworded in two documents and seven text replacements in two spec files.
- Flags: none - no code, test, schema, CI or deploy change; it records limits that exist on `master` and changes no check.
- Builder: Jay (low, no flag). Reviewers: Rita (PR, new round).
- Tests: atdd - recorded decision: the card above and Rita's findings F1-F5.
- Estimate (agent hours): Jay 0.5-1 h, unmeasured; review and CI waiting excluded.

## Problem

The text on PR #252 says the hooks of a repository that holds the restricted root capture nothing except in two cases. Rita measured three more git layouts that are still captured (a separate git directory named `.git`, a `.git` symlink, a bare repository with `--work-tree` and a linked worktree), and no list of unusual layouts is known to be complete. The text also gives `git gc` 3 months from the move, which is wrong, omits `commit --amend`, and records an acceptance without saying who accepted or when.

When this ships, the documents and criterion 34 describe the skip for ordinary setups, give examples of what can still be captured without promising a complete list, and tell the reader not to use such setups with the restricted root. AXON behaves exactly as before.

## Shape

1. `README.md` (exists) and `SETUP.md` (exists): the three hook paragraphs are reworded.
2. `.specs/features/f0-4b-privacy-gaps/plan.md` (exists): criterion 34 is reworded and its limits bullet replaced.
3. `.specs/features/f0-4b-privacy-gaps/checks.md` (exists): the heading and the docs proof of C34 follow.
4. out: no file under `src/`, `tests/` or `.github/` changes.

```mermaid
flowchart LR
    A["1. README.md (exists), SETUP.md (exists)"] --> Z["4. out: no closed list of limits"]
    B["2. .specs/features/f0-4b-privacy-gaps/plan.md (exists)"] --> Z
    C["3. .specs/features/f0-4b-privacy-gaps/checks.md (exists)"] --> Z
```

**Changes underneath**

| Front | What changes |
| --- | --- |
| domain | nothing; no verdict, message or counter changes. Criterion 34's SHALL now covers ordinary git setups, with unusual ones outside its promise |
| stored data | nothing to migrate |
| readers | people reading the install docs and the F0.4b spec; the greps of C17 stay; the docs grep of C34 gets a new phrase |

Data: none - documentation only.

## Surface

None - nothing consumed outside changes.

## Landing

None - tracked Markdown only; `git revert` restores it.

- Nothing in this change is hard to reverse

## Exact text

All old strings are as at PR #252 head `7bd9d37b83c7792955c15817f330640bc1d2ef24`; each occurs exactly 1 time.

In `README.md` and `SETUP.md` (`SETUP.md` keeps its 3-space indent), replace the three paragraphs that start `If a git repository contains the restricted root`, `Commits can still be captured in two setups` and `A commit made inside the restricted root` with P1, P2 and P3, one blank line between them.

P1:

```text
If a git repository contains the restricted root (in its main folder or in a worktree), its git hooks are skipped for commits, pulls and rebases in ordinary git setups, from any folder or linked worktree. The next two paragraphs give examples of what can still be captured; they are not a complete list. A separate clone kept elsewhere is another repository and is captured.
```

P2:

```text
Unusual git setups can still be captured. Examples: a repository made with --separate-git-dir whose main folder holds the restricted root, used from another folder with --git-dir or GIT_DIR, or, when that git directory is itself named .git, used through a linked worktree; a .git that is a symlink, used from another folder with --git-dir; a bare repository used with --work-tree on a folder that holds the restricted root, for commits made in one of its linked worktrees; and a worktree moved with mv, not git worktree move, so that it now holds the restricted root, for commits made in the repository's other folders until git worktree repair, run with the new path, records the move. Run that repair right away: git gc can drop the old record the next time it runs (its 3-month default counts from the last change of the worktree index, not from the move), and then the repair fails and those commits are still captured. Do not use setups like these with the restricted root. Git hooks need git 2.36 or later: on an older git with a restricted root set, every hook capture on the machine is skipped as unclear.
```

P3:

```text
A commit made inside the restricted root can also still be captured after git carries it to a repository outside, for example by pull, merge, rebase, cherry-pick or commit --amend: when a clone kept elsewhere pulls or amends it, or when a branch committed in a worktree kept inside the root is merged in an outside folder. Hooks judge where they run, not where a commit was first made.
```

E1, criterion 34 line (`.specs/features/f0-4b-privacy-gaps/plan.md`). Replace:

```text
except in the cases of the Known limits bullet below
```

with:

```text
except in unusual git setups, of which the Known limits bullet below gives examples, not a complete list
```

E2, the whole Known limits bullet (`.specs/features/f0-4b-privacy-gaps/plan.md`). Replace:

```text
    - Known limits (accepted; they override this criterion's SHALL; found by Vera, `delta-acceptance-e0d2d35.md` sections 4 and 8): (a) a `--separate-git-dir` repository whose main folder holds T, with `core.worktree` unset, used from another folder through `--git-dir` or `GIT_DIR` without `--work-tree` naming the main folder: `git worktree list` names only the git directory and the hook is not in a linked worktree, so the main folder is never compared and the commit is captured (this needs AXON hooks already inside that git directory; `axon install-hooks` cannot create them when `.git` is a file); (b) a linked worktree moved with `mv` so that it now holds T: git still lists the old path, so commits made in the repository's other folders are captured until `git worktree repair <new path>` records the move; once git has pruned the old record (`git worktree prune`, or `git gc` after 3 months by default) that repair fails and they stay captured (a commit in the moved worktree is judged by its own folder and skipped); (c) git older than 2.36 has no `git worktree list -z`: with a restricted root set, every hook event not already `IN`, in every repository, is skipped as `unclear (git_failed)`, so nothing leaks, and neither this criterion's nor criterion 6's capture as before holds there; (d) a commit made inside T can still be captured after git carries it to a repository outside by pull, merge, rebase or cherry-pick: a separate clone elsewhere that pulls it, a merge, cherry-pick or rebase run in an outside folder of a branch committed in a linked worktree kept inside T (of a repository with no working tree containing T), or commits of a repository or clone inside T pulled into one outside. A hook judges where it runs and its repository, never where a commit was first made; cloning alone runs no capture handler. git 2.36 is the minimum for the hooks; with `restricted_root = "none"` no git call is added.
```

with:

```text
    - Known limits (examples, not a complete list; they override this criterion's SHALL; accepted by Sammy on 2026-11-29, question cards "Aprovar (Recomendado)" (Otto 64adee6b-0459-4380-a584-564db599543d) and "Texto não exaustivo (Recomendado)" (Otto 75d8b216-5090-429e-b30a-cd789fdde69b), recorded in `.specs/features/f0-4b-hook-limits-docs/plan.md`; found by Vera, `delta-acceptance-e0d2d35.md`, and Rita, PR #252 review 6105363966): (a) git directory outside the main folder, or bare: the folder that holds T can be missing from what is compared. Examples: a `--separate-git-dir` repository whose main folder holds T, with `core.worktree` unset, used from another folder through `--git-dir` or `GIT_DIR` without `--work-tree` naming the main folder (this needs AXON hooks already inside that git directory; `axon install-hooks` cannot create them when `.git` is a file); the same layout with the git directory named `<dir>/.git`, also for a commit in a linked worktree, because git lists `<dir>`, which holds a `.git`, so the unclear rule does not apply; a `.git` that is a symlink, used from another folder through `--git-dir`; a bare repository used with `--work-tree` on a folder that holds T, for a commit in one of its linked worktrees (the `bare` entry is not compared); (b) a linked worktree moved with `mv` so that it now holds T: git still lists the old path, so commits made in the repository's other folders are captured until `git worktree repair <new path>` records the move; `git worktree prune`, or `git gc` once the worktree index is older than 3 months (default, counted from the index, not from the move, so it can be the first run after it), drops the record, `repair` then fails and those commits stay captured (a commit in the moved worktree is judged by its own folder and skipped); (c) git older than 2.36 has no `git worktree list -z`: with a restricted root set, every hook event not already `IN`, in every repository, is skipped as `unclear (git_failed)`, so nothing is captured, and neither this criterion's nor criterion 6's capture as before holds there; (d) a commit made inside T can still be captured after git carries it to a repository outside, for example by pull, merge, rebase, cherry-pick or `commit --amend`: a separate clone elsewhere that pulls or amends it, a merge, cherry-pick or rebase run in an outside folder of a branch committed in a linked worktree kept inside T (of a repository with no working tree containing T), or commits of a repository or clone inside T pulled into one outside. A hook judges where it runs and its repository, never where a commit was first made; cloning alone runs no capture handler. Do not use unusual git setups with T. git 2.36 is the minimum for the hooks; with `restricted_root = "none"` no git call is added.
```

E3, Accepted cost bullet (`.specs/features/f0-4b-privacy-gaps/plan.md`). Replace:

```text
that whole repository captures nothing from git hooks, work unrelated to T included
```

with:

```text
the git hooks of that whole repository are skipped, work unrelated to T included
```

E4, the whole pinned docs bullet (`.specs/features/f0-4b-privacy-gaps/plan.md`). Replace:

```text
    - `SETUP.md` (indented as its neighbours) and the `README.md` Quickstart SHALL each gain, as its own paragraph right after criterion 17's first line, `If a git repository contains the restricted root (in its main folder or in a worktree), its git hooks capture nothing at all: every commit, pull and rebase is skipped, from any folder or linked worktree, except in the two cases named in the next paragraph. A separate clone kept elsewhere is another repository and is captured.`, and then, as the next two paragraphs, `Commits can still be captured in two setups: a repository made with --separate-git-dir whose main folder holds the restricted root, used from another folder with --git-dir or GIT_DIR; and a worktree moved with mv, not git worktree move, so that it now holds the restricted root. In the second, commits made in the repository's other folders are captured until git worktree repair, run with the new path, records the move; run it before git prunes the old record (git gc does so after 3 months by default), because after that the repair fails and those commits are still captured. Git hooks need git 2.36 or later: on an older git with a restricted root set, every hook capture on the machine is skipped as unclear.` and `A commit made inside the restricted root can also still be captured after git carries it to a repository outside, by pull, merge, rebase or cherry-pick: for example when a clone kept elsewhere pulls it, or when a branch committed in a worktree kept inside the root is merged in an outside folder. Hooks judge where they run, not where a commit was first made.` Criterion 17's lines are unchanged.
```

with:

```text
    - `SETUP.md` (indented as its neighbours) and the `README.md` Quickstart SHALL each gain, as its own paragraph right after criterion 17's first line, `If a git repository contains the restricted root (in its main folder or in a worktree), its git hooks are skipped for commits, pulls and rebases in ordinary git setups, from any folder or linked worktree. The next two paragraphs give examples of what can still be captured; they are not a complete list. A separate clone kept elsewhere is another repository and is captured.`, and then, as the next two paragraphs, `Unusual git setups can still be captured. Examples: a repository made with --separate-git-dir whose main folder holds the restricted root, used from another folder with --git-dir or GIT_DIR, or, when that git directory is itself named .git, used through a linked worktree; a .git that is a symlink, used from another folder with --git-dir; a bare repository used with --work-tree on a folder that holds the restricted root, for commits made in one of its linked worktrees; and a worktree moved with mv, not git worktree move, so that it now holds the restricted root, for commits made in the repository's other folders until git worktree repair, run with the new path, records the move. Run that repair right away: git gc can drop the old record the next time it runs (its 3-month default counts from the last change of the worktree index, not from the move), and then the repair fails and those commits are still captured. Do not use setups like these with the restricted root. Git hooks need git 2.36 or later: on an older git with a restricted root set, every hook capture on the machine is skipped as unclear.` and `A commit made inside the restricted root can also still be captured after git carries it to a repository outside, for example by pull, merge, rebase, cherry-pick or commit --amend: when a clone kept elsewhere pulls or amends it, or when a branch committed in a worktree kept inside the root is merged in an outside folder. Hooks judge where they run, not where a commit was first made.` Criterion 17's lines are unchanged.
```

E5, Verify bullet (`.specs/features/f0-4b-privacy-gaps/plan.md`). Replace:

```text
`grep -c 'its git hooks capture nothing at all' SETUP.md README.md`
```

with:

```text
`grep -c 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' SETUP.md README.md`
```

E6, C34 heading line (`.specs/features/f0-4b-privacy-gaps/checks.md`). Replace:

```text
**C34** - A commit or merge run from a folder in T is skipped, and so is every git hook event of a repository with a working tree that contains T, linked worktrees included; unlistable working trees skip as unclear; another repository is captured (AC 34, added and changed by Sammy 2026-11-29)
```

with:

```text
**C34** - A commit or merge run from a folder in T is skipped, and so are, in ordinary git setups, the git hook events of a repository with a working tree that contains T, linked worktrees included (limits in AC 34, examples only); unlistable working trees skip as unclear; another repository is captured (AC 34, added and changed by Sammy 2026-11-29)
```

E7, C34 docs proof (`.specs/features/f0-4b-privacy-gaps/checks.md`). Replace:

```text
grep -c 'its git hooks capture nothing at all' $f
```

with:

```text
grep -c 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' $f
```

In `.specs/features/f0-4b-hook-limits-docs/`: replace `plan.md` with this plan plus the builder's `Approved` line (the card's words as Otto quotes them), and rewrite `checks.md` from the criteria below, one proof per criterion; its limits row maps each of (a)-(d) to the grep of criterion 3.

## Criteria

### S1: the documents promise no complete list (P1)

**Acceptance Criteria**

1. WHEN this change merges THEN `README.md` and `SETUP.md` SHALL each contain P1, P2 and P3 exactly 1 time, as 3 consecutive paragraphs in that order
   - Verify: `for f in README.md SETUP.md; do test "$(grep -cF 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' $f)" = 1 && test "$(grep -cF 'they are not a complete list' $f)" = 1 && test "$(grep -cF 'Unusual git setups can still be captured' $f)" = 1 && test "$(grep -cF 'Do not use setups like these with the restricted root' $f)" = 1 && test "$(grep -cF 'Run that repair right away' $f)" = 1 && test "$(grep -cF 'Git hooks need git 2.36 or later' $f)" = 1 && test "$(grep -cF 'cherry-pick or commit --amend' $f)" = 1 && grep -A2 -F 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' $f | tail -1 | grep -qF 'Unusual git setups can still be captured' && grep -A2 -F 'Unusual git setups can still be captured' $f | tail -1 | grep -qF 'can also still be captured after git carries it' || exit 1; done`, and the three paragraphs compared with this plan in the diff.
   - Red at 7bd9d37: the first grep prints `0` in both files.
2. WHEN this change merges THEN `README.md`, `SETUP.md`, the F0.4b `plan.md` and `checks.md` SHALL each contain 0 of these 6 closed-list phrases: `capture nothing at all`, `two cases`, `two setups`, `captures nothing from git hooks`, `every git hook event`, `except in the cases of`
   - Verify: `for f in README.md SETUP.md .specs/features/f0-4b-privacy-gaps/plan.md .specs/features/f0-4b-privacy-gaps/checks.md; do for s in 'capture nothing at all' 'two cases' 'two setups' 'captures nothing from git hooks' 'every git hook event' 'except in the cases of' ; do test "$(grep -cF "$s" $f)" = 0 || exit 1; done; done`
   - Red at 7bd9d37: each of the 6 phrases occurs in at least 1 of the 4 files.

### S2: criterion 34 states the limits and who accepted them (P1)

**Acceptance Criteria**

3. WHEN this change merges THEN criterion 34 SHALL carry edits E1-E5, with 1 `Known limits` bullet that holds each of the cases (a), (b), (c) and (d), the acceptance with its date and cards, and the recommendation
   - Verify: `f=.specs/features/f0-4b-privacy-gaps/plan.md; for s in '(a) git directory outside the main folder, or bare' '(b) a linked worktree moved with' '(c) git older than 2.36' '(d) a commit made inside T can still be captured' 'Known limits (examples, not a complete list' 'Texto não exaustivo (Recomendado)' 'Do not use unusual git setups with T' ; do test "$(grep -cF "$s" $f)" = 1 || exit 1; done`, and E1-E5 compared with this plan in the diff. Each case has its own grep, so removing one case fails it.
   - Red at 7bd9d37: the first grep, for case (a), prints `0`.
4. WHEN this change merges THEN the F0.4b `checks.md` SHALL carry E6 and E7: its C34 heading limited to ordinary git setups and its docs proof on the new phrase, each exactly 1 time
   - Verify: `f=.specs/features/f0-4b-privacy-gaps/checks.md; test "$(grep -cF 'in ordinary git setups, the git hook events' $f)" = 1 && test "$(grep -cF 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups' $f)" = 1`
   - Red at 7bd9d37: both counts are `0`.

### S3: nothing else changes (P1)

**Acceptance Criteria**

5. WHEN the PR is ready for review THEN outside `.specs/features/f0-4b-hook-limits-docs/` it SHALL change exactly 4 files (`README.md`, `SETUP.md`, the F0.4b `plan.md` and `checks.md`) and 0 files under `src/`, `tests/` and `.github/`; the C17 greps and the new C34 docs grep SHALL print `1`; CI SHALL be green on the head
   - Verify: `for f in README.md SETUP.md; do for s in DENY_RESTRICTED_TREE_WRITE 'There is no override' 'never by which files were opened' 'Old conversations are judged' 'its git hooks are skipped for commits, pulls and rebases in ordinary git setups'; do test "$(grep -c "$s" $f)" = 1 || exit 1; done; done; test "$(grep -c AXON_SESSION_ROOT SETUP.md)" = 1 && test "$(git diff --name-only origin/master...HEAD | grep -v '^.specs/features/f0-4b-hook-limits-docs/' | LC_ALL=C sort | tr '\n' ' ')" = ".specs/features/f0-4b-privacy-gaps/checks.md .specs/features/f0-4b-privacy-gaps/plan.md README.md SETUP.md "`, and the PR's CI run.
   - Red at 7bd9d37: the new C34 phrase counts `0`, and the file list lacks the F0.4b `checks.md`.

## Dependencies

- PR #252 at 7bd9d37; no other change has to land first.

## Out of scope

| Excluded | Why |
| --- | --- |
| Fixing any capture limit or the old-git skip | Sammy: no code change |
| A complete list of unusual git setups | Sammy: not promised |
| Editing the Shared F0.4b plan r13 | it stays the record of what #250 was built from; this plan holds the change |
| The C17 lines, `Work that runs under the restricted root is not captured` included | approved text of F0.4b, not a list of git setups |

## Assumptions

| Assumption | Chosen default | Rationale | Confirmed? |
| --- | --- | --- | --- |
| The F0.4b `checks.md` may change here, unlike r3 | yes, its C34 heading and docs proof only | its proof greps the removed phrase and its heading promises every event | n - Rita's review |

**Open questions:** none - all resolved or logged above.

## Gate

Command: `for f in README.md SETUP.md .specs/features/f0-4b-privacy-gaps/plan.md .specs/features/f0-4b-privacy-gaps/checks.md; do for s in 'capture nothing at all' 'two cases' 'two setups' 'captures nothing from git hooks' 'every git hook event' 'except in the cases of' ; do test "$(grep -cF "$s" $f)" = 0 || exit 1; done; done`

The PR's CI jobs must also be green on the head.

## Sources

- Rita `RESULT.md` (38ee5499...) and review 6105363966, findings F1-F5.
- Re-checked with plain git 2.55 on Windows, 2026-11-29: the git directory named `.git` lists `store` and not the main folder, `core.worktree` unset; with a worktree index 4 months old, `mv` then one `git gc` dropped the record and `repair` failed. The symlink, bare and `commit --amend` cases are Rita's measurements, not repeated. No AXON code run; nothing on Linux or on git older than 2.36.
- Vera `delta-acceptance-e0d2d35.md` (7b46ab8a...), sections 4, 5 and 8; `plan-hook-limits-docs-r2.md` (339c12c8...).

## Revision 4 delta

From r3 (ec425e89). Plan text only.

| Finding | r4 disposition |
| --- | --- |
| Sammy's card | no closed list anywhere; examples, not complete; recommendation not to use such setups (criteria 1 and 2) |
| Rita F1 | the three layouts are in P2 and case (a) |
| Rita F2 | P2 and case (b): `gc` can drop the record on its first run after the move |
| Rita F3 | `commit --amend` in P3 and case (d) |
| Rita F4 | one grep per case (criterion 3) |
| Rita F5 | who accepted and when, with the cards, inside the bullet |

Criteria: 4 -> 5. Files outside the feature folder: 3 -> 4 (F0.4b `checks.md` added).
