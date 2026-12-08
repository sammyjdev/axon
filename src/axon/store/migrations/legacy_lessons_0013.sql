-- The part of 0013_partition_provenance that the `legacy` lessons database gets
-- (docs/storage.md, "the lessons route"): it has no migration runner, so
-- `LessonStore.init` runs this file on every init. Same statements as 0013 for the
-- schema `provenance` and the table `lessons`; every statement can run again.

CREATE SCHEMA IF NOT EXISTS provenance;

CREATE TABLE IF NOT EXISTS provenance.process_session (
    id                 text PRIMARY KEY,
    origin_agent       text NOT NULL,
    identity_partition text NOT NULL
        CHECK (identity_partition IN ('client', 'employer', 'personal')),
    process_kind       text NOT NULL,
    started_at         timestamptz NOT NULL,
    source_session     text,
    recorded_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS provenance.adoption (
    id                 bigserial PRIMARY KEY,
    adoption_id        text NOT NULL,
    txid               xid8 NOT NULL DEFAULT pg_current_xact_id(),
    identity_partition text NOT NULL
        CHECK (identity_partition IN ('client', 'employer', 'personal')),
    scope              text NOT NULL,
    counts             jsonb NOT NULL,
    os_user            text NOT NULL,
    terminal           text NOT NULL,
    at                 timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS adoption_txid ON provenance.adoption (txid, identity_partition);

CREATE OR REPLACE FUNCTION provenance.refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $f$
BEGIN
    RAISE EXCEPTION 'provenance.% is append-only (%)', TG_TABLE_NAME, TG_OP
        USING ERRCODE = '42501';
END
$f$;

CREATE OR REPLACE TRIGGER refuse_change_row
    BEFORE UPDATE OR DELETE ON provenance.process_session
    FOR EACH ROW EXECUTE FUNCTION provenance.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_truncate
    BEFORE TRUNCATE ON provenance.process_session
    FOR EACH STATEMENT EXECUTE FUNCTION provenance.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_row
    BEFORE UPDATE OR DELETE ON provenance.adoption
    FOR EACH ROW EXECUTE FUNCTION provenance.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_truncate
    BEFORE TRUNCATE ON provenance.adoption
    FOR EACH STATEMENT EXECUTE FUNCTION provenance.refuse_change();
ALTER TABLE provenance.process_session ENABLE ALWAYS TRIGGER refuse_change_row;
ALTER TABLE provenance.process_session ENABLE ALWAYS TRIGGER refuse_change_truncate;
ALTER TABLE provenance.adoption ENABLE ALWAYS TRIGGER refuse_change_row;
ALTER TABLE provenance.adoption ENABLE ALWAYS TRIGGER refuse_change_truncate;

ALTER TABLE public.lessons
    ADD COLUMN IF NOT EXISTS identity_partition text,
    ADD COLUMN IF NOT EXISTS origin_agent text,
    ADD COLUMN IF NOT EXISTS origin_session text,
    ADD COLUMN IF NOT EXISTS origin_commit text,
    ADD COLUMN IF NOT EXISTS source_session text;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'public.lessons'::regclass
           AND conname = 'lessons_origin_session_fkey'
    ) THEN
        ALTER TABLE public.lessons ADD CONSTRAINT lessons_origin_session_fkey
            FOREIGN KEY (origin_session) REFERENCES provenance.process_session (id);
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS lessons_identity_partition_idx
    ON public.lessons (identity_partition);

-- Whether this database runs with 0013 (Fase 3, settled mid-build for criterion 17): the
-- row of 0013 here. The read-only way back deletes it, and the guard then refuses every
-- UPDATE and DELETE of a partitioned row too, so an older binary reads but changes
-- nothing. The next open of this code writes the row again.
CREATE TABLE IF NOT EXISTS provenance.applied (
    version    text PRIMARY KEY,
    applied_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO provenance.applied (version) VALUES ('0013_partition_provenance')
    ON CONFLICT (version) DO NOTHING;

-- Door 2, the guard (S2). Postgres refuses, with SQLSTATE 42501 and the code in HINT:
-- - an INSERT whose partition is not client, employer or personal, or that declares no
--   origin (`partition_missing`, `origin_missing`; the foreign key checks the session);
-- - an UPDATE that changes the partition (`partition_conflict`) or the origin
--   (`origin_changed`) of a row that has an origin;
-- - an UPDATE or DELETE of a row without an origin, a legacy row (`legacy_read_only`).
-- Two exceptions: the counters named as trigger arguments (`lessons.retrieved_count`,
-- `lessons.last_retrieved_at`), and the partition of a row without one set from NULL
-- to P, with no other column changed, in the transaction that already wrote its
-- `provenance.adoption` row for P. No setting authorizes anything. The triggers are
-- ENABLE ALWAYS: they fire with `session_replication_role = replica` too.
-- [guard function: the same text in 0013_partition_provenance.sql and
-- legacy_lessons_0013.sql]
CREATE OR REPLACE FUNCTION provenance.guard_item() RETURNS trigger
LANGUAGE plpgsql AS $f$
DECLARE
    counters text[] := COALESCE(TG_ARGV::text[], '{}'::text[]);
    old_row jsonb;
    new_row jsonb;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.identity_partition IS NULL
           OR NEW.identity_partition NOT IN ('client', 'employer', 'personal') THEN
            RAISE EXCEPTION 'axon: %.% refuses a row without a known partition',
                TG_TABLE_SCHEMA, TG_TABLE_NAME
                USING ERRCODE = '42501', HINT = 'partition_missing';
        END IF;
        IF NEW.origin_agent IS NULL OR NEW.origin_agent = ''
           OR NEW.origin_session IS NULL THEN
            RAISE EXCEPTION 'axon: %.% refuses a row without a declared origin',
                TG_TABLE_SCHEMA, TG_TABLE_NAME
                USING ERRCODE = '42501', HINT = 'origin_missing';
        END IF;
        RETURN NEW;
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM provenance.applied WHERE version = '0013_partition_provenance'
    ) AND NOT (TG_OP = 'UPDATE' AND TG_NARGS > 0
               AND to_jsonb(OLD) - COALESCE(TG_ARGV::text[], '{}'::text[])
                   = to_jsonb(NEW) - COALESCE(TG_ARGV::text[], '{}'::text[])) THEN
        RAISE EXCEPTION 'axon: %.% is read-only after the way back of 0013 (%)',
            TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP
            USING ERRCODE = '42501', HINT = 'way_back_read_only';
    END IF;
    IF OLD.origin_agent IS NULL THEN
        IF TG_OP = 'UPDATE' THEN
            old_row := to_jsonb(OLD) - counters;
            new_row := to_jsonb(NEW) - counters;
            IF TG_NARGS > 0 AND old_row = new_row THEN
                RETURN NEW;
            END IF;
            IF OLD.identity_partition IS NULL
               AND NEW.identity_partition IN ('client', 'employer', 'personal')
               AND old_row - 'identity_partition' = new_row - 'identity_partition'
               AND EXISTS (
                   SELECT 1 FROM provenance.adoption a
                    WHERE a.txid = pg_current_xact_id()
                      AND a.identity_partition = NEW.identity_partition) THEN
                RETURN NEW;
            END IF;
        END IF;
        RAISE EXCEPTION 'axon: %.% keeps a legacy row as it is (%)',
            TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP
            USING ERRCODE = '42501', HINT = 'legacy_read_only';
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF NEW.identity_partition IS DISTINCT FROM OLD.identity_partition THEN
        RAISE EXCEPTION 'axon: %.% keeps a row in its partition', TG_TABLE_SCHEMA, TG_TABLE_NAME
            USING ERRCODE = '42501', HINT = 'partition_conflict';
    END IF;
    IF (NEW.origin_agent, NEW.origin_session, NEW.origin_commit, NEW.source_session)
       IS DISTINCT FROM
       (OLD.origin_agent, OLD.origin_session, OLD.origin_commit, OLD.source_session) THEN
        RAISE EXCEPTION 'axon: %.% keeps the first origin of a row',
            TG_TABLE_SCHEMA, TG_TABLE_NAME
            USING ERRCODE = '42501', HINT = 'origin_changed';
    END IF;
    RETURN NEW;
END
$f$;
-- [end guard function]

CREATE OR REPLACE TRIGGER provenance_guard
    BEFORE INSERT OR UPDATE OR DELETE ON public.lessons
    FOR EACH ROW EXECUTE FUNCTION provenance.guard_item('retrieved_count', 'last_retrieved_at');
ALTER TABLE public.lessons ENABLE ALWAYS TRIGGER provenance_guard;
