# Recall ruler: results (2026-12-24)

Target not met: hit@5 10k 21/40 (target >= 28), hit@1 10k 6/40 (target >= 12); pairs 10k 5/12
and time 1.0x meet theirs. No ranking change entered, so `rank` stays as on master 718d087.

All runs: no network, no database, no model, Wilson 95% in brackets. Full report and raw JSON
stay outside the public repo (the data sets cannot be published here).

## Repeat

- The ruler reproduces the 2026-12-24 measurement list for list (500 of 500 top-5 lists).
- Two runs per commit with `PYTHONHASHSEED` 0 and 1 give the same `results_sha256`.
- `regras.json` (sha256 `7f30cdb6...060ce`) was chosen on the development questions only and
  recorded before any ladder run.

## Ladder (each step against the last that entered; none did, so all against base)

| metric | base | A1 (IDF) | A2 (BM25, b 0.25) | A4 (silence, t 0.3) |
|---|---|---|---|---|
| hit@5 10k | 21/40 (37.5-67.1) | 25/40 (47.0-75.8) | 25/40 (47.0-75.8) | 17/40 (28.5-57.8) |
| hit@1 10k | 6/40 (7.1-29.1) | 7/40 (8.8-31.9) | 11/40 (16.1-42.8) | 4/40 (4.0-23.1) |
| newer above older 10k | 5/12 | 4/12 | 4/12 | 4/12 |
| silent 10k | 0/55 | 0/55 | 0/55 | 15/55 |
| LongMemEval-S any turn | 304/470 (60.3-68.9) | 347/470 (69.7-77.6) | 347/470 (69.7-77.6) | 253/470 (49.3-58.3) |
| entered | - | no: pairs 10k < 5 | no: pairs 10k < 5, 1k < 6 | no: loses hits |

- A3 (score band tie) stayed out on the development questions (band 0 won).
- Time, 10k, 535 calls: p50 1.24-1.27x of base; p95 about 4-5x (word rarity computed per call).
- S1 (score the whole LongMemEval-S turn, no 250 cut): any turn 259/470 against 304: worse.

## What this does not prove

- 40 questions give overlapping intervals; A1/A2's gain and A1's one lost pair are within noise.
- Some development memories are ruler targets too, and 6 of the 12 pairs use development questions.
- The ruler chose which steps enter, so a final number would be slightly optimistic.
- The development set (20 answerable) barely tells the values apart: hit@5 6-7/20; b 0.25 and
  0.5 tied (6/20, 0/20 hit@1) and the smaller-value rule decided, as it did for the A3 bands,
  which all tied.
- Invented data is not real use. This is not the official LongMemEval score.

## Slow write (finding only, nothing fixed)

`axon_remember` took 71.5 ms per write at 2,000 memories, 147.7 at 5,000 and 305.5 at 10,000.
Each write reads and folds every memory of the project (`src/axon/store/memory.py:147-149`,
JSON decode at `:73`) and `_next_id` takes the MAX over all decisions
(`src/axon/store/pg_decision_repository.py:63-68`). In memory, without a database, the JSON
decode and fold of 10,000 rows take about 68-77 ms; the rest of the 305.5 ms is unexplained
without Postgres. A fix belongs to another plan.
