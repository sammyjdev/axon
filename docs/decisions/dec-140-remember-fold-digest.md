# dec-140: `axon_remember` looks up the same text by `fold_digest`

- Status: Accepted
- Date: 2026-12-25
- Relates to: Fase 4 door 5 (memory as decisions), 0013 (partition and provenance)

## Decision

`decisions` gets a nullable column `fold_digest` (migration `0015_fold_digest`): the
sha256, in hex, of `fold(body).strip()`, defined once as `axon.store.memory.fold_digest`
(no body counts as the empty text). It is indexed with the partition and the project:
`decisions_fold_digest_idx (fold_digest, identity_partition, (frontmatter->>'repo'))`.

- Every writer of `decisions` stores it: `remember`, the import of OpenBot memories (the
  digest of the full text), `save_decision` (also when it updates a row) and
  `add_decision`.
- `remember` reads only the rows of the project and partition with the same digest or no
  digest yet, in id order, and confirms the equality of the folded text in Python. The
  first such row in id order is the answer, as with the full read.
- In the same transaction each `remember` fills up to 1,000 rows of its project and
  partition that have an origin and no digest, in id order, with `fold_digest IS NULL` in
  the UPDATE. Rows of other projects or partitions are not read. Rows without an origin
  stay NULL (the guard of 0013 keeps them read-only) and are still read by the lookup.
- The migration reads no row and gathers no statistics. Way back: `axon db way-back 0015`
  (drops the index, the column and the version row; 0014 and 0013 go back only after it).

## Why

1. **The time was the full read.** Before this change, on a disposable Postgres 16.16 with
   seeded synthetic memories (commit f3c5035, seed 20261224, 3 x 100 writes, 2 vCPU AMD
   EPYC 9355P, 2026-12-25), the median `remember` took 28.4 ms with 1,000 memories and
   262.5 ms with 10,000 (ratio 9.23); the read and fold of every row of the project was
   93.3 percent of the growth. The measurement and the choice are in
   `Shared/evidence/axon/gravacao-lenta/escolha.md`; the result after the change is in
   `relatorio.md` there.
2. **The same answers.** The digest only narrows which rows are read; equality is still
   the folded text, NULL rows are still read, and the order is still the id. A
   differential test runs the old code and the new one on equal databases and compares
   every answer and row (`tests/store/test_remember_differential_pg.py`).
3. **Reversible.** One column and one index, no data rewritten by the migration; the way
   back removes both and the old code ignores the column.

## Known cost: legacy rows without an origin

Rows without an origin never get a digest, so while a project and partition has them,
every `remember` still reads and folds them, and the backfill query still looks at them.
Measured on the same kind of database (10,000 seeded rows, `dec-001`..`dec-5000` made
legacy, seed 20261225, 2 vCPU AMD EPYC 9355P, Postgres 16.16, 2026-12-25), after the
5,000 rows with an origin were filled: the median `remember` took 77.8 ms, against 5.9 ms
with no legacy rows. Median of 50 calls of each step: the lookup fetch 10.7 ms, the
Python fold of the 5,000 legacy rows 45.7 ms, and the backfill query 7.3 ms (its
`EXPLAIN (ANALYZE, BUFFERS)` is in `explain-preenchimento.txt` next to the report). This
cost is accepted for this change (Settled mid-build, 2026-12-25). The number of legacy
rows in production was not measured. Legacy rows get a follow-up of their own.
