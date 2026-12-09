-- 0013_read_only: the block of docs/storage.md, "Code downgrade after 0013", Read-only way back.
-- tests/fase4/test_s2_way_back.py keeps the two the same text. One transaction.
DELETE FROM provenance.applied WHERE version = '0013_partition_provenance';
DO $$
BEGIN
    IF to_regclass('public.schema_version') IS NOT NULL THEN
        DELETE FROM public.schema_version WHERE version = '0013_partition_provenance';
    END IF;
END $$;
