-- 0015_fold_digest (axon-gravacao-lenta, S1, dec-140): `axon_remember` finds the same
-- text through an index instead of reading every memory of the project.
--
-- One nullable column and one index; no row is read, changed or deleted here, so the
-- file runs in about the same time with 10 or 100,000 decisions. `fold_digest` is the
-- sha256, in hex, of `fold(body).strip()` (`axon.store.memory.fold_digest`): every
-- writer of `decisions` fills it, and each `remember` fills up to 1,000 old rows that
-- have an origin and no digest yet, in id order. Rows without an origin stay NULL (the
-- guard of 0013 keeps them read-only); the lookup still reads the NULL rows, so a row
-- with no digest is found as before.
--
-- Both statements can run again (IF NOT EXISTS), as in 0013.
-- No statistics are gathered here: autovacuum does it, and the plan of the lookup is
-- correct without them for the sizes measured.
-- Way back: `axon db way-back 0015`.

ALTER TABLE public.decisions ADD COLUMN IF NOT EXISTS fold_digest text;

CREATE INDEX IF NOT EXISTS decisions_fold_digest_idx ON public.decisions
    (fold_digest, identity_partition, (frontmatter->>'repo'));
