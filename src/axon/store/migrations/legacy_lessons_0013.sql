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
