# Usage Guide

This guide covers the day-to-day AXON workflow after the engine and vault
are already set up.

## Session Checklist

Before starting a work session:

```bash
cd /path/to/axon
set -a
source .env.local
set +a

axon --help
docker compose ps
```

If your repository lives elsewhere, export `AXON_ENGINE` first.

## No provider key

No AXON command or MCP tool calls an LLM or an embedding provider
([dec-138](decisions/dec-138-stop-code-vectors.md)). The only LLM call left is
the vault hook that promotes TILs (`vault/til_promoter`).

## Core Commands

AXON no longer indexes or searches code: agents read code with their own tools.
What AXON answers is what happened in earlier sessions:

```bash
axon status                 # decisions captured for this repo
axon activity search "..."  # past conversations: session, date, role, snippet
axon activity backfill      # import every Claude Code / Codex transcript (--dry-run counts)
axon note "..."             # a free-form session note
axon gain                   # historical compression telemetry
```

Inside an agent, the MCP tools do the same: `axon_get_context`,
`get_session_memory`, `axon_search`, `axon_search_lessons`.

## Knowledge Capture

The TIL pipeline (`pb til`: save / list / promote / convert-to-howto) was
removed in dec-125 along with the rest of `pb`. The closest thing today is a
free-form session note:

```bash
axon note "Qdrant ids should have used uuid5 instead of raw SHA1 hex"
```

`axon note` is an alias for `axon session note` — one free-text note per
call, no list/promote/howto pipeline.

## ADR Workflow

```bash
axon adr add --project axon --title "Use UUID5 for deterministic decision ids"
axon adr list --project axon
```

Use ADRs for decisions that should remain queryable later. `axon adr` also
has `sync` — see `axon adr --help`.

A commit is captured only when it carries a signal, with no LLM: an `arch:` or
`decision:` subject, or an `ADR-Decision: <title>` trailer, becomes a draft
decision; a `Lesson: <title>` trailer becomes a lesson draft under
`.axon/lesson-draft/`. A plain commit touches nothing.

## Career context

`career` is a context value, not a command group. `pb career metrics/brief/interview` were removed in dec-125
with no replacement.

## Expansion and Deep Research

`pb deep suggest` and `pb expand run/review/approve` were removed in
dec-125 with no replacement; there is no staged draft-review pipeline today.

## Cost and Compression

`pb cost today/week/compression` were removed in dec-125.
`axon gain [--json]` shows the compression telemetry recorded until the
compressor left with `ask` (dec-138): windows, tokens saved, daily trend and
the p50/mean/p95/max compression ratio. `docs/METRICS.md` explains each number.

```bash
axon gain
```

## Context Safety

Available contexts:

- `knowledge`
- `career`
- `personal`
- `work`

Rules worth keeping:

- Use explicit `--ctx work` only when you really want restricted retrieval.
- Do not mix vault data into the repository itself.

## Tool risk gating

MCP tools exposed by `axon serve` are classified into three risk classes
and gated by `PolicyRegistry.decide_tool_action`:

| Risk | Tools | Gate |
| --- | --- | --- |
| `read` | `axon_get_context`, `axon_search`, `axon_search_lessons`, `get_session_memory`, `get_adrs`, `axon_validation_stats`, `axon_health` | Always allowed; emits `invoke` + `output` trace stages. |
| `write` | `axon_capture`, `axon_capture_event`, `axon_session_start`, `axon_session_end`, `axon_handoff`, `axon_record_lesson`, `axon_record_outcome`, `save_adr` | Denied with `DENY_RESTRICTED_TOOL_WRITE` when `ctx` is `work`. Otherwise allowed. |
| `destructive` | none since dec-138 | Would require `AXON_ALLOW_DESTRUCTIVE` truthy (`1` / `true` / `yes` / `on`, case-insensitive), denied with `DENY_DESTRUCTIVE_NO_CONSENT` otherwise. |

Every denial emits a `ComplianceEvent` to the canonical audit log
(`axon.observability.compliance`) and a `policy` trace stage under the
call's `trace_id`.

See [`dec-109`](decisions/dec-109-tool-tracing-and-risk-gating.md) for the
full design.

## Verification metric

`axon_validation_stats` returns the verification pass rate over judged
decisions. The LLM judge that scored drafts on push is retired, so the stats
cover the decisions it scored before then.
The aggregate accepts a `repo` filter (`repo=None` aggregates the whole
workspace) and a `threshold` (must be `> 0`; the default `3.5` matches
the judge's 0–5 scale).

```python
axon_validation_stats(repo="axon", threshold=3.5)
# → {"n_total": 12, "n_scored": 9, "n_passed": 6, "pass_rate": 0.6667,
#    "threshold": 3.5}
```

Internally, `Decision.judged: bool` is the source of truth for
"already scored"; `validation_score == 0.0` is **no longer** treated as
the unjudged sentinel, so legitimately-bad decisions are not re-judged
on every push.

## Recommended Daily Loop

```bash
# start of day — the SessionStart hook prints .axon/context.md; or ask the agent
# to call axon_get_context / get_session_memory
axon status

# while working
axon note "important implementation note for project-x"

# end of day
axon status
axon gain
```

## MCP Usage

AXON also exposes the same knowledge through MCP for agentic tools such
as Claude Code and Copilot. The local CLI remains the easiest way to validate
behavior before relying on editor integrations.

### Local HTTP and the memory tools (Fase 4)

`axon serve` speaks stdio by default. `axon serve --transport http --host 127.0.0.1
--port 8766 [--tools memory]` serves MCP streamable HTTP, stateless, at `/mcp`:

- the host must be loopback, or it exits 1 (`refusing non-loopback host`) before binding;
- the token is the content of `AXON_MCP_TOKEN_FILE`, 32 characters at least, or it exits 1
  (`mcp_token_missing`); every request needs `Authorization: Bearer <token>`, anything
  else gets `401 {"error": "unauthorized"}`; another `Host` gets 421, another `Origin` 403;
- no session is kept, so a restart costs no client a `Session not found`.

`--tools memory` lists exactly four tools. An agent's memories are `active` decisions of the
project `openbot-<AXON_AGENT>` in the process partition:

- `axon_remember(text)` → `remembered <id>`, or `already remembered <id>` for the same whole
  text after folding; `empty_text` for a blank one. The text is stored whole, never cut: up
  to `AXON_MEMORY_MAX_CHARS` characters (Python `len`; absent or empty = 2000, an integer
  from 250 to 2000 = that value, read on each write; any other value refuses every write
  with `invalid_memory_limit` while `axon_recall` keeps working). A longer text is
  `text_too_long` and a text with a secret of a known shape is `secret_detected`: nothing is
  stored, and only the code comes back (write the fact without the value, or split it);
- `axon_recall(query, limit=5)` (1 to 20) → `- <id> (<date>): <text>` for memories sharing a
  word of 3+ characters anywhere in the text, each shown whole on one line. The score is
  `max(C, J - 1)`: C the distinct shared words in the origin mark plus the first 250
  characters, J the most distinct shared words inside one 250-character stretch of the
  text (a text of up to 250 characters has J = C). Higher score first, then newer, then id;
  a memory that matches only in scattered words past character 250 comes after the others;
  `no memories matching`;
- `axon_forget(id)` → `forgotten <id>`, or `not_found` (also for an id of another project or
  partition); `axon forget --project <p> --id <id>` does the same from a shell;
- `axon_health()`.

A failure is one closed code (`not_found`, `schema_behind`, `timeout`, `unknown_tool`, ...).
The trace holds the tool, `ok`, latency, the sha8 and length of each text, the ids returned
and on failure the exception type and code, never a message. `AXON_STATEMENT_TIMEOUT_MS`
bounds every pooled statement and `AXON_TOOL_TIMEOUT_S` every tool call; either ends with
`timeout`. A call on a pooled connection that died is retried once on a new one.

## Recall supersession (opt-in)

`recall_context` can demote *superseded* decisions so a stale one never outranks
the decision that revised it. It is **off by default** — the legacy ranking is
byte-for-byte unchanged unless you opt in.

Enable it by passing a similarity seam. AXON ships no embedder since dec-138,
so bring any object with `embed_one(text) -> list[float]`:

```python
from axon.recall.strategy import recall_context
from axon.recall.supersession import make_embedding_similarity

out = await recall_context(
    repo,
    store=store,
    enable_supersession=True,
    similarity=make_embedding_similarity(my_embedder),
)
```

A stale decision is **demoted, never dropped** (rank × 0.02) — it stays fully
recallable. Detection requires shared scope (overlapping files/symbols) **and** a
confirmed revision: a revision verb in the newer summary (EN/PT, e.g.
`drop`/`replace`/`substitui`) or a near-duplicate (cosine ≥ 0.93). Additive work
in the same area is deliberately *not* treated as supersession.

Default-off on purpose: real-data validation suppressed false positives but has
not yet measured recall on reworded revisions. See
[`docs/decisions/dec-115-supersession-ranking-penalty.md`](decisions/dec-115-supersession-ranking-penalty.md).

## Upgrading past migration 0008

Migration `0008_session_memory_session_id` is forward-only. It is applied by the
first upgraded AXON command that initializes the session store. After that, an
older AXON that uses the same database can no longer save session memory: its
insert fails because the unique index it relies on is now partial.

Before upgrading:

1. Stop the older writers (hooks and servers) of every installation that shares
   the database.
2. Upgrade all of those installations to code that knows migration 0008 before
   they write again.
3. Do not downgrade the code alone afterwards.

If an older installation already tried to save, or you rolled the code back:

- Redeploy the upgraded code. Keep the spool: do not delete `pending/` or
  `pending-quarantine/` under `.axon/` (or `$AXON_DATA_ROOT`).
- In each place that has such files, run `axon pending recover` if
  `pending-quarantine/` is not empty (older code quarantines these failures when
  it drains), then `axon pending drain`.

A true downgrade needs its own approved database recovery plan, a tested backup
taken before the upgrade, and a decision about the writes made after that backup.
Do not recreate the full unique index: two sessions may now hold identical
content, so it can fail, and deleting or merging those rows loses data.

## When Something Looks Wrong

Check these first:

```bash
axon health
axon doctor
```

If those fail, the problem is usually one of:

- env vars not loaded in the current shell (`AXON_PG_URL` in particular —
  defaults to port 5433, but a `docker-compose.override.yml` can remap it)
- the `axon-postgres` container not running (`docker compose ps axon-postgres`)
- vault path mismatch
