# Setup per machine

How a machine gets the `axon` CLI, the MCP server and the git hooks. The
quickstarts under `docs/` cover a first install with its own Postgres; this file
covers each further machine of one owner.

## Roles

| Role | Runs | Needs |
|---|---|---|
| Server | the `axon-postgres` container (Postgres, port 5433) | Docker, `./setup.sh` |
| Client | the `axon` CLI, the MCP server, the git hooks | network access to the server's port 5433 |
| No AXON | nothing | no `~/.local/bin/axon`; the agent hooks that call it are left out |

No role needs a provider key: no commit and no MCP tool calls an LLM or an
embedding provider (dec-138). The optional vault hook is the only LLM call left.

## Client

1. Install the CLI from the engine checkout. It is a pipx snapshot, so repeat
   this after every pull that lands on master:

   ```bash
   pipx install --force ~/dev/axon
   ```

   The binary lands in `~/.local/bin/axon`, the path the agent hooks call.

2. Point it at the server. A plain pipx install reads the environment only
   (an editable install also loads the checkout's `.env.local`). Put these in
   your shell rc: the git hooks run with whatever environment git inherits, and
   without them a commit silently falls back to `localhost`:

   ```bash
   export AXON_PG_URL=postgresql://axon:axon@<server>:5433/axon
   export AXON_LESSONS_PG_URL=postgresql://axon:axon@<server>:5433/axon_lessons
   export AXON_VAULT="$HOME/vault"
   ```

3. Register the MCP server (stdio) once, with the same values, because the
   agent does not inherit your shell:

   ```bash
   claude mcp add axon -s user \
     -e AXON_PG_URL="$AXON_PG_URL" \
     -e AXON_LESSONS_PG_URL="$AXON_LESSONS_PG_URL" \
     -e AXON_VAULT="$AXON_VAULT" \
     -- ~/.local/bin/axon serve
   ```

   Claude Code passes the project root to the server (CLAUDE_PROJECT_DIR); for other clients set AXON_SESSION_ROOT to the session's project directory, or MCP writes are refused while a restricted root is set.

4. Declare the machine, then onboard each repo where decisions should be
   captured, and check. AXON captures nothing until this has run once on the machine.

   ```bash
   axon bootstrap --identity --restricted-root <dir or none> --work-projects <names or none>
   ```

   Work that runs under the restricted root is not captured: git hooks skip, axon note and axon adr add refuse, MCP write tools are denied (DENY_RESTRICTED_TREE_WRITE), and conversations, activity run and activity import are skipped. Rerun axon install-hooks in each repo so the hooks show this.

   If a git repository contains the restricted root (in its main folder or in a worktree), its git hooks capture nothing at all: every commit, pull and rebase is skipped, from any folder or linked worktree, except in the two cases named in the next paragraph. A separate clone kept elsewhere is another repository and is captured.

   Commits can still be captured in two setups: a repository made with --separate-git-dir whose main folder holds the restricted root, used from another folder with --git-dir or GIT_DIR; and a worktree moved with mv, not git worktree move, so that it now holds the restricted root. In the second, commits made in the repository's other folders are captured until git worktree repair, run with the new path, records the move; run it before git prunes the old record (git gc does so after 3 months by default), because after that the repair fails and those commits are still captured. Git hooks need git 2.36 or later: on an older git with a restricted root set, every hook capture on the machine is skipped as unclear.

   A commit made inside the restricted root can also still be captured after git carries it to a repository outside, by pull, merge, rebase or cherry-pick: for example when a clone kept elsewhere pulls it, or when a branch committed in a worktree kept inside the root is merged in an outside folder. Hooks judge where they run, not where a commit was first made.

   Conversations are checked only by where they ran (the recorded folders and their git repository), never by which files were opened: a session started outside the restricted root, or in a folder that contains it, that reads or edits files inside is stored. Do that work in a session started inside the restricted root.

   Old conversations are judged by today's folders and settings, and axon activity backfill has no date filter: take such files out before running it, and do not resume them.

   AXON also refuses when it cannot prove a location is outside it: another disk or mount, a mount below the restricted root or your work, a filesystem other than ext, XFS, Btrfs, tmpfs or overlay, or a name differing only in letter case. There is no override.

   ```bash
   axon init /path/to/repo
   axon health
   ```

   `axon health` reports Postgres, vault and git. List the repo in
   `~/.claude/axon/ROUTER.md`, the single source of truth for onboarded repos.

## No AXON

Leave `~/.local/bin/axon` absent and do not register the MCP server. The agent
settings generator in agents-skills drops the hooks that call the binary when
it is missing.
