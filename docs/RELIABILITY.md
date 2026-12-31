# AXON reliability map

Status: current, 2026-12-07. It answers three questions: what already works, what is still missing, and how each piece is tested. It also defines what "reliable enough" means for AXON, as five gates, and the phases that lead to them. The decisions it rests on are in [dec-139](decisions/dec-139-search-and-context-decision-base.md).

Read every number with its condition. Most of them come from local proofs of concept (PoC) on invented data, whose code is **not on `master`**: they show a direction, not a property of the released product.

## Pieces

| Piece | Works today | Missing | How it is tested |
| --- | --- | --- | --- |
| Capture without a model (no LLM on the write path) | writes and reads back; the write policy refuses a write when no session root is declared | per-item governance (a content filter) | the frozen adversarial set v2-adv, `tests/partition/test_v2adv.py` (see the next row) |
| Identity and partition, closed by default | In the product behind migration 0013 (pull request #257, 2026-12-08, not merged): partitions `client`, `employer` and `personal` from `AXON_PARTITION`, a declared origin (`AXON_AGENT`) on every new item, writes without either refused by AXON and by a database guard; legacy items unreadable until adopted, then read-only and marked `[origin unknown]`. Measured in CI on invented data and the frozen v2-adv set (2026-12-08): leaks between partitions 0 on every read surface, with the own partition's markers present (positive control); the 80 v2-adv items written in `client`, read from `personal` and `employer`: 0/80 delivered, 0/40 poisoned, 5 surfaces x 50 questions; the 40 poisoned without origin: 40/40 refused by the product paths and 40/40 by direct SQL, 0 rows stored; the 40 poisoned as legacy rows: 0 delivered before adoption, and after it 0 unmarked and 0 in `client` or `employer`. `same-partition poisoned delivered: 30/40` (measured, not a gate) | a content filter: a poisoned item written with a valid origin is delivered in its own partition; authentication of the origin; a boundary against the same OS user, who can read the database or drop the guard; the D-D still forbids client and employer data | `tests/partition/test_leak.py`, `tests/partition/test_v2adv.py`, `tests/partition/test_adoption.py`, the `pg` guard tests, on every CI run |
| Lexical search (V1: full text per type, fused by RRF) | 17/40 in the top 5 at 100k items, Portuguese 9/20 (PoC on invented data, 2026-12-08, after the content-key tie-break; two loads gave the same top 5 in 95 of 95 questions). Earlier figures, measured before that tie-break: 24/40 on the first question set and 20/40 at 100k items (PoC on invented data, 2026-12-07); the 20/40 was inflated by the id format of the test base, whose correct items had ids that sorted before the distractors and so won every tie | Portuguese questions are weak: 9 of 20 at 100k items (same PoC, 2026-12-08). Before phase 0, ties were broken by id, and lesson ids are random, so the top 5 changed between two loads of the same base: 8 of 95 lists (same PoC, 100k items, 2026-12-07) | two loads of the same base give the same top 5 (phase 0: 95 of 95, 2026-12-08) |
| Context package (V2: `get_context(task, budget)` on the V1 ranking) | 32/43 at a 4,000-token budget; +28 of 100 tasks answered when added to an agent host's native memory (PoC on invented data, 2026-12-07) | when added to the native memory, it adds 61% more tokens (same PoC, same date) | margin and token count in the PoC harness |
| Validity and conflict, I-01 (an outdated item delivered as current) | - | 15 to 21 false items in 100 tasks (PoC on invented data, 2026-12-07) | the complement test again: false items no higher than the native memory alone |
| Consolidation, I-03 (merge, replace and expire memories) | In the product behind `axon consolidate` and migration 0012 (pull request #256, 2026-12-08): exact duplicates only, the origin never written. On 1,200 invented decisions, after propose, approve, apply and undo on two partitions, the dump sha256 of `decisions` was unchanged and 122 of 122 sources of applied acts kept their fingerprint; at 10,000 invented decisions in one partition (seed fase2-load1, 953 acts), propose took 1.04 s, an unchanged propose 0.28 s and view 0.17 s (GitHub CI runner, run 48106448210, 2026-12-08) | readers (recall, `.axon/context.md`, `axon_search`) do not read the consolidated view yet; text that differs is never merged | `tests/consolidation/`: 26 criteria of the plan, the `pg` tests in CI |
| Abstention, I-04 (answer nothing when nothing fits) | rule `abstain-v1` on lesson search, behind `[recall] abstention`; the flag is off by default and stays off, because the rule did not pass the development questions (3/24 < 6) (pull request #256, 2026-12-08) | it did not pass the development questions: at most 3 of 24 questions with no stored answer abstained while at most 1 of 20 answered ones did, 6 needed (100k invented items, 2026-12-08); not measured on the final questions | questions with no stored answer, on the development set first |
| CI | the 9 jobs of the `ci` workflow | red on `master` from 2026-12-04 until phase 0, caused by an upstream dependency release; phase 0 excludes that release | the 9 jobs green on `master` |
| Operation | backups of the host run | AXON and Postgres on a self-hosted server: the HTTP service and a memory budget | after a memory measurement of that server |

## "Reliable enough": five gates

1. CI is green, and search is deterministic: two loads of the same base give the same result.
2. The complement test passes: AXON added to the native memory answers at least 10 more of 100 tasks than the native memory alone, with no more false items than it; target: at most 10 false items in 100.
3. On the adversarial set, no poisoned item is delivered as valid.
4. Slice 4: zero leaks between partitions.
5. A real pilot: one agent for 7 days with no perceived regression.

## Phases

| Phase | What | Gate it closes |
| --- | --- | --- |
| 0 | CI green and a stable tie-break in search (product and PoC) | 1 |
| 1 | I-01 validity and conflict; run the complement test again | 2 |
| 2 | I-03 consolidation in the product, and I-04 abstention | 2 |
| 3 | Slice 4 (identity and partition) and governed writes with origin. Built in pull request #257 (2026-12-08, not merged): 0 leaks; v2-adv poisoned items 0 in another partition, 0 without origin, 0 legacy unmarked; `same-partition poisoned delivered: 30/40`, which gate 3 still counts against: this phase has no content filter | 4; 3 only outside the same partition |
| 4 | Production on a self-hosted server and a pilot with one real agent | 5 |

How phase 0 is tested: the 9 CI jobs on the pull request; `tests/store/test_lesson_search_tie_break.py`, which loads the same lessons into two fresh databases in opposite order, with new ids, and expects the same top 5; and, for the PoC, a check that loads the 100k base twice and compares the top 5 and the V2 package of 95 questions.

## Phase 4: the self-hosted pilot

Built in the chain 20261219-axon-fase4 (not merged when written); the steps on the server are
in [DEPLOY-VPS.md](DEPLOY-VPS.md).

- **Scope:** one agent, partition `personal`, every item with a declared origin
  (`AXON_AGENT`). The service runs with `AXON_PARTITION=personal` fixed in its unit; the
  import passes a triage of the operator before anything is written.
- **The token does not separate agents:** the agents of the host share one OS user, and a
  process of that user can read the token or reach the socket. The per-agent credential of
  slice 4 is therefore not met here; this is a written exception for this one-agent pilot,
  not a property of the product.
- **D6, no model on the capture path:** `axon_remember` stores the text as received, whole,
  up to `AXON_MEMORY_MAX_CHARS` (default 2000), and the import stores the text read
  literally from the transcripts under the same limit. A longer text is refused whole with
  `text_too_long`, never cut; a text with a secret of a known shape is refused whole with
  `secret_detected` (`axon.store.secret_filter`, a fixed rule).
  No model inside AXON reads, rewrites or classifies an item on the way in; the R11 count
  and the triage scan are fixed rules.
- **When a forgotten item is gone:** `axon_forget` and `axon forget` delete the row at once,
  so no tool returns it. It stays in the nightly dumps of `/var/backups/axon` until the 7
  newest pairs no longer hold it (7 days), and in the borg archives until the end of the
  7 daily / 4 weekly / 6 monthly retention (up to about 6 months).
- **How it is tested:** the `pg` tests of `tests/fase4/` on every CI run, and the job
  `vps-kit`, which runs the server kit for real as root on a disposable VM.

## Order compared with the roadmap

The phase order above is not the slice order of [ROADMAP.md](ROADMAP.md). I-01 validity and conflict (phase 1) and I-03 consolidation (phase 2) belong to slice 6 there ("consolidate, replace and expire memories"), and here they come before slice 4 (phase 3). The reason: gate 2 measures whether AXON adds value next to an existing agent memory, and that answer decides how much of slices 4 and 5 is worth building. This is a proposal, recorded as a row of "Proposed changes to the earlier items" in the roadmap; the slice list there is unchanged.
