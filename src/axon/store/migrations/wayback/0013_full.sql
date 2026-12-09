-- 0013_full: the block of docs/storage.md, "Code downgrade after 0013", Full way back (the second block).
-- tests/fase4/test_s2_way_back.py keeps the two the same text. One transaction.
DO $$
DECLARE
    t text;
    n bigint;
    tables text[] := ARRAY[
        'decisions', 'adr', 'sessions', 'session_memory', 'session_note', 'code_change',
        'failure_record', 'outcome_record', 'activity_sessions', 'activity_events',
        'activity_evidence_links', 'lessons'];
BEGIN
    FOREACH t IN ARRAY tables LOOP
        IF to_regclass(format('public.%I', t)) IS NOT NULL THEN
            EXECUTE format(
                'SELECT count(*) FROM public.%I WHERE identity_partition IS NOT NULL', t)
                INTO n;
            IF n > 0 THEN
                RAISE EXCEPTION 'full way back refused: % has % partitioned row(s)', t, n;
            END IF;
        END IF;
    END LOOP;
    FOREACH t IN ARRAY tables LOOP
        IF to_regclass(format('public.%I', t)) IS NOT NULL THEN
            EXECUTE format('DROP TRIGGER IF EXISTS provenance_guard ON public.%I', t);
        END IF;
    END LOOP;
    IF to_regclass('consolidation.act') IS NOT NULL THEN
        EXECUTE 'DROP TRIGGER IF EXISTS provenance_guard ON consolidation.act';
    END IF;
    DELETE FROM provenance.applied WHERE version = '0013_partition_provenance';
    IF to_regclass('public.schema_version') IS NOT NULL THEN
        DELETE FROM public.schema_version WHERE version = '0013_partition_provenance';
    END IF;
END $$;
