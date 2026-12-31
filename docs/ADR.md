# AXON ADRs

Status: active public summary

This document captures the architectural decisions that are still relevant to
external users and contributors. Historical planning material is kept in the
private source repository and is not required to understand or run the public
project.

## ADR-001: Separate data and engine paths

- Decision: keep the knowledge vault outside the engine repository.
- Definition:
  - `AXON_VAULT=~/vault`
  - `AXON_ENGINE=/path/to/axon`
- Rationale: prevents mixing user data with runtime code and reduces the risk
  of accidental disclosure.

## ADR-002: Task-based model routing

- Status: retired by dec-138 (the router is gone; no commit or MCP tool calls
  an LLM). Kept for history. Previously extended by dec-106 (concrete models now come from the active
  provider profile; tier shape preserved).
- Decision: route cloud models by task type with an explicit fallback.
- Definition (tier shape):
  - trivial/completion -> Haiku-class model
  - code analysis -> Sonnet-class model
  - architecture/deep reasoning -> Opus-class model
  - fallback -> Haiku-class model
- Concrete models per profile:
  - PAID: `openrouter/anthropic/claude-{haiku,sonnet,opus}-4` (D2 verbatim)
  - BUDGET: `deepinfra/meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo`,
    `openrouter/meta-llama/llama-3.3-70b-instruct`,
    `deepinfra/meta-llama/Llama-3.3-70B-Instruct-Turbo`
- Rationale: keeps cost and quality predictable; profile system lets users
  pick between a low-cost open-weight Llama tier (cents per month) and the
  paid Claude tiers, without changing the tier semantics.

## ADR-003: Local Ollama models

- Status: retired by dec-138 (nothing classifies or compresses with a model any
  more). Kept for history. Was opt-in as of dec-106.
- Decision: standardize on lightweight local models for classification and
  compression, with heavier models reserved for larger hardware.
- Default models when enabled:
  - `phi3:mini`
  - `gemma4:e4b`
  - `gemma4:26b`
- Rationale: reduce cloud cost and preserve low-latency local operation.
  Default off because the recommended onboarding hardware (16 GB laptop)
  does not run these models comfortably; users with capable hosts re-enable
  explicitly.

## ADR-004: Split graph backends by responsibility

- Status: retired by dec-138 (the code-dependency graph and GLYPH retrieval are
  gone). Kept for history. Partially revoked earlier by dec-101 (Neo4j dropped; see docs/decisions/);
  extended by dec-116 (graph-aware context retrieval is now delegated to the
  GLYPH library `glyph-kg`; AXON no longer reimplements graph retrieval).
- Decision: use Redis for code dependency relationships and Neo4j only for
  Mem0-style memory relationships.
- Rationale: the two graph use cases have different query patterns and
  operational concerns.

## ADR-005: Java chunker quality gate

- Status: retired by dec-138 (AXON no longer chunks or indexes code).
- Decision: treat the Java chunker as a TDD-first, high-risk subsystem.
- Quality bar:
  - real-world Spring fixtures;
  - explicit chunk boundary assertions;
  - no promotion of chunker changes without a passing suite.
- Rationale: retrieval quality depends directly on chunk fidelity.

## ADR-006: Explicit restricted-context access

- Decision: restricted contexts must never be searched implicitly.
- Mechanism:
  - separate collections by context;
  - explicit context selection for restricted data;
  - CLI and MCP guardrails.
- Rationale: preserve isolation between general knowledge and sensitive context.

## ADR-007: Layered architecture

- Decision: organize the engine into watcher/embedder/store/router/MCP layers.
- Rationale: isolates responsibilities and makes testing and evolution easier.

## ADR-008: Local-first runtime stack

- Decision: use Docker Compose with Qdrant, Redis, Postgres, Langfuse, and
  Ollama, with CPU/GPU profiles. (Neo4j was evaluated and dropped per dec-101.)
- Rationale: provide a reproducible local environment across laptops and
  desktops.
- **Superseded by dec-121 (accepted 2026-06-29):** persistence is consolidated on
  a single PostgreSQL instance. Qdrant, Redis, and SQLite are all retired (dec-101
  is now fully superseded); only Postgres (+ optional Ollama) remains.

## ADR-009: Knowledge split

- Decision: separate rapid capture from deeper reference material.
- Shape:
  - `knowledge/daily` for TILs and quick notes;
  - `knowledge/deep` for durable reference material.
- Rationale: maintain capture speed without losing long-term organization.

## ADR-010: Validated compression

- Status: retired by dec-138 (the caveman compressor left with `ask`).
- Decision: context compression is accepted only when it preserves required
  anchors and avoids prompt contamination.
- Consequence: AXON may keep the original context when compression is not
  trustworthy.
- Rationale: token savings are only useful when retrieval fidelity survives the
  compression pipeline.

## ADR-011: AXON stays agent-agnostic

- Status: the agent-agnostic positioning stands. The original "Odisseu is an
  optional external consumer" framing is **superseded by dec-116**: the Odisseu
  project became GLYPH, now an integrated graph-retrieval dependency, not an
  optional external consumer.
- Decision: position AXON as a self-hosted context, memory, and
  governance engine for AI systems rather than as a deep agent runtime.
- Shape:
  - AXON exposes CLI, MCP, and future API/profile surfaces;
  - AXON stays usable by any agent (Claude Code, Codex, Cursor) and is not
    coupled to a single consumer;
  - GLYPH is consumed through a clean, independently-tested dependency boundary
    (dec-116), kept swappable.
- Rationale: deep-agent-first positioning would narrow adoption, overfit the
  engine to one consumer, and reduce AXON's value as shared
  infrastructure for other developers and teams.

## ADR-012: Distribution-first roadmap for external developer adoption

- Decision: the next product phase prioritizes installation, hardware-fit,
  profiles, and guided customization over new deep-agent-specific features.
- Shape:
  - support modes: `full-local`, `hybrid-local`, `remote-infra`, `minimal`;
  - support targets: macOS, Linux, Windows/WSL2, CPU-first and GPU-capable
    machines;
  - provide `axon bootstrap`, `axon doctor`, profiles, and profile-driven defaults
    before broader domain-pack expansion.
- Rationale: AXON only becomes a credible shared tool when another
  developer can install, size, and use it without inheriting the author's
  machine assumptions.

## ADR-013: Tool risk classification, policy gate, and tracing middleware

- Status: accepted via dec-109.
- Decision: every MCP tool carries a risk class (`read` / `write` /
  `destructive`) enforced by a single decorator that also emits standard
  `invoke` / `policy` / `output` / `error` trace stages under a shared
  `trace_id`.
- Mechanism:
  - `@traced_tool(risk=...)` wraps every tool; reads skip the policy gate;
    writes deny on RESTRICTED ctx; destructive additionally require
    `AXON_ALLOW_DESTRUCTIVE` truthy.
  - `PolicyRegistry.decide_tool_action` returns a `PolicyDecision` and
    emits a `ComplianceEvent` through the same audit channel as cloud
    routing.
  - `on_commit` is idempotent by `(repo, git_hash)`; `Decision.judged`
    distinguishes "unscored" from "judged with score 0.0".
- Rationale: makes AXON usable as a harness primitive — uniform
  observability and a single guardrail surface instead of per-tool
  ad-hoc checks. Extends ADR-006 (restricted-context isolation) to the
  tool layer.
- Reference: [`dec-109`](decisions/dec-109-tool-tracing-and-risk-gating.md).

## Capture & Memory Robustness (dec-110..114)

Five-round red-team consolidation on context capture, ADR inference, write
concurrency, and hook integration. Consolidated rationale and absorbed
attack vectors previously lived in `CAPTURE_ROBUSTNESS.md`, archived
2026-09-23 as materialized (see `docs/README.md`); the decisions below
are the durable record.

- [dec-100](decisions/dec-100-rename-prometheus-to-axon.md): rename Prometheus to AXON.
- [dec-101](decisions/dec-101-revoke-d4-drop-neo4j.md): drop Neo4j.
- [dec-102](decisions/dec-102-cut-scope-router-cloud-profiles.md): freeze router cloud profiles.
- [dec-103](decisions/dec-103-cross-agent-mcp-primary.md): MCP primary, file-based fallback.
- [dec-104](decisions/dec-104-event-driven-not-time-driven.md): event-driven capture, not time-driven.
- [dec-105](decisions/dec-105-migrate-domain-models-to-pydantic.md): migrate domain models to Pydantic v2.
- [dec-106](decisions/dec-106-routing-profiles.md): FREE (Groq + NIM) and PAID (OpenRouter + paid Groq); the FREE tier's models are superseded by dec-128.
- [dec-107](decisions/dec-107-validation-strategy.md): validation strategy via GitHub Actions.
- [dec-108](decisions/dec-108-complete-axon-rename.md): complete Prometheus -> AXON rename (closes dec-100 followups).
- [dec-110](decisions/dec-110-declarative-memory-signal.md): ADR inference
  only fires when commit contains `arch:`/`decision:` prefix or
  `ADR-Decision:` trailer. Eliminates ~95% of noise.
- [dec-111](decisions/dec-111-adr-validation-layers.md): L1-L3 deterministic
  gates (structural + lexical + polarity) with density check and structural
  detector; dormant draft pool; L1 in two tiers (light in hook, full in
  background) with explicit triggers.
- [dec-112](decisions/dec-112-sqlite-wal-pending-dir.md): SQLite WAL + retry
  with explicit fallback to `.axon/pending/` (unique paths, atomic rename);
  drain idempotent with quarantine pattern; no daemon, no IPC.
- [dec-113](decisions/dec-113-hooks-pre-commit-framework.md): AXON never
  mutates `core.hooksPath` or `.git/hooks/` by default; integrates as
  pre-commit framework entry; `axon hooks install` requires `--apply`.
- [dec-114](decisions/dec-114-doctor-diagnostic-first.md): `axon doctor` has
  three modes (default read-only, `--apply` opt-in interactive, `--ci` JSON
  exit-0); validates commit-msg toolchain compatibility for `arch:` signal.
- [dec-115](decisions/dec-115-supersession-ranking-penalty.md): soft supersession via ranking penalty in recall.
- [dec-116](decisions/dec-116-glyph-graph-delegation.md): delegate graph-aware context retrieval to GLYPH.
- [dec-117](decisions/dec-117-glyph-vs-graphiti-graph-layer.md): keep GLYPH for the code graph; borrow Graphiti's bi-temporal model for decision supersession.
- [dec-118](decisions/dec-118-rtkx-vs-llmlingua-compression-baseline.md): (superseded by dec-137) keep rtkx for reversible compression; use LLMLingua-2 as the lossy benchmark baseline.
- [dec-119](decisions/dec-119-canonical-activity-stores-for-live-renderers.md): canonical activity/savings stores as the single source for live renderers (familiar, gain, dashboard).
- [dec-120](decisions/dec-120-no-langchain-langgraph-chat.md): no LangChain / LangGraph / built-in chat; keep the governed router and lean deps.
- [dec-121](decisions/dec-121-postgres-unified-storage.md): unify persistence on PostgreSQL (pgvector + JSONB); keep GLYPH as the graph retrieval layer.
- [dec-122](decisions/dec-122-local-roles-backend-gpt-oss-120b.md): back the
  local roles (scoring, compressor) with gpt-oss-120b on hosted inference; split
  scoring→Groq / compressor→Cerebras to stack the free quotas; `ctx=work` stays
  local. Lands the eval harness `axon.benchmark.model_eval`; production wiring is
  a follow-up.
- [dec-125](decisions/dec-125-retire-pb-entry-point.md): `axon` becomes the
  single, complete CLI entry point, finishing the T6.3 unification; every
  still-relevant `pb.py` command (`hooks`, `pending`, `portability`,
  `configure`, `note`, `session-save`, `index-dev`, `setup`, plus the merged
  `doctor`) is re-registered onto it, `init` is renamed `bootstrap` to avoid a
  name collision, the permanently-cut T6.3 commands stay cut, and the stray
  `pb` binary is retired for good.
- [dec-126](decisions/dec-126-adr-classifier-gpt-oss-contract.md): ADR classifier moves to gpt-oss-120b with a 2000-token output contract.
- [dec-127](decisions/dec-127-bedrock-generation-backend.md): AWS Bedrock joins
  the generation providers through the existing litellm funnel (`bedrock/`
  prefix, opt-in `AXON_PROVIDER_BEDROCK`, AWS profile/region via AXON-scoped
  envs, boto3 as the `[bedrock]` extra) instead of a parallel boto3 adapter
  path, so breaker/rate/budget/usage capture apply unchanged; reachable via
  the pinned-model escape hatch, not the D2 tiers.
- [dec-128](decisions/dec-128-budget-profile-model-substitution.md): the FREE profile's
  model table is dead; it is renamed `budget` and repointed to
  live DeepInfra and OpenRouter Llama models.
- [dec-129](decisions/dec-129-stable-repo-identity.md): linked worktrees use the
  parent repository's bare name from `git rev-parse --git-common-dir`, preserving
  existing non-git fallback behaviour and making worktree decisions reachable.
- [dec-130](decisions/dec-130-adr-provenance-fail-closed.md): ADR provenance is
  fail-closed (`llm-inferred` by default) and only an interactive prompt may
  claim human authorship; prompt fencing is mitigation by convention, the label
  is what holds.
- [dec-131](decisions/dec-131-ctx-partitions-retrieval.md): a non-protected ctx
  orders retrieval instead of partitioning it - code indexed as `personal` was
  invisible to `ctx=knowledge`, which is what made 121 packs empty and
  compression look broken; `work` isolation unchanged.
- [dec-132](decisions/dec-132-class-header-chunk.md): the Python chunker emits a
  header chunk for each class declaration - it previously descended into
  `class_definition` emitting nothing, so 33% of a benchmark's expected anchors
  were never indexed and the recall ceiling sat at 0.670; +0.181 recall for 19%
  fewer tokens.
- [dec-133](decisions/dec-133-chunker-version-invalidates-cache.md): the file
  cache keys on the chunker version as well as the file's sha1 - dec-132 shipped
  and only 75 of 575 files reindexed, because unchanged source hid the improved
  chunker behind the cache.
- [dec-134](decisions/dec-134-prompt-time-delivery.md): a fourth delivery channel
  for lessons at `UserPromptSubmit`, suspended by its own Step 0 - the
  retrospective replay it required came back 2 of 6, and dec-135 explains what
  that measurement actually found.
- [dec-135](decisions/dec-135-corpus-coverage.md): coverage, not ranking, is the
  larger gap in the lessons corpus - roughly 30% of real mistakes have a lesson
  that would have prevented them, on n=13 with a 95% CI of [12.7%, 57.6%]; two
  retrievers measured, neither discriminating, and no similarity threshold that
  separates hits from misses.
- [dec-136](decisions/dec-136-operational-activity-history.md): operational
  activity history (Claude Code, Codex, AGY session/turn/tool-call records) is
  durable evidence in a separate PostgreSQL subsystem, not semantic memory -
  links to existing memory/decision records require an explicit ID, never a
  shared timestamp or workspace path.
- [dec-137](decisions/dec-137-remove-rtkx.md): rtkx and the rtk filter proxy are removed from AXON and the machine; the rtkx stage compressed 0 percent in AXON's own telemetry, and the proxy was net-neutral with measured failure modes (supersedes dec-118).
- [dec-138](decisions/dec-138-stop-code-vectors.md): AXON stops vectorizing code and becomes the memory of the work done with agents; the code index, `search_code`, `ask`, ADR inference, the router and the gnomon HTTP endpoint are removed, only signal commits are captured, and lesson search is Postgres full-text (supersedes ADR-002 to 005, ADR-010, dec-106, dec-116, dec-122).
- [dec-139](decisions/dec-139-search-and-context-decision-base.md): decision base for search and context: lexical V1 plus the V2 context package, vectors out until a new fact, no ready-made memory tool adopted, idea order I-03, I-01, I-04, local rather than cloud, and no real data before slice 4; the pieces, gates and phases are in `RELIABILITY.md`.
- [dec-140](decisions/dec-140-long-memory-order.md): an agent memory is stored whole up to `AXON_MEMORY_MAX_CHARS` (default 2000), a longer one is `text_too_long` and one with a secret of a known shape is `secret_detected`, never cut; recall counts the origin mark plus the first 250 characters, and a long memory scores `max(C, J - 1)` with J the best 250-character window.
- [dec-141](decisions/dec-141-remember-fold-digest.md): `axon_remember` finds the same text through `decisions.fold_digest` (sha256 of the folded text) and its index, filled by every writer and backfilled 1,000 rows per write, instead of reading every memory of the project; the answer stays the one of the full read (migration 0015, way back `axon db way-back 0015`).
