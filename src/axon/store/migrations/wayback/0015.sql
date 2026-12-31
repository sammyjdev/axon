-- 0015: the way back of 0015_fold_digest (axon-gravacao-lenta, crit 15). It drops the
-- index, the column and the row that says 0015 is applied, in one transaction. No other
-- column or row changes; `axon db migrate` brings 0015 back with every digest NULL.
DROP INDEX IF EXISTS public.decisions_fold_digest_idx;
ALTER TABLE public.decisions DROP COLUMN IF EXISTS fold_digest;
DELETE FROM public.schema_version WHERE version = '0015_fold_digest';
