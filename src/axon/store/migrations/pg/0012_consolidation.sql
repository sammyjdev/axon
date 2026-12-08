-- 0012_consolidation (I-03): a separate area for consolidation acts. It only creates:
-- nothing in public.decisions changes, and every statement can run again.
-- Way back: docs/storage.md, "Code downgrade after 0012".

CREATE SCHEMA IF NOT EXISTS consolidation;

-- Fingerprint of a whole decisions row (frontmatter, body, vault_path, created_at).
-- The time is written with an explicit format, so DateStyle and TimeZone do not change it.
CREATE OR REPLACE FUNCTION consolidation.fingerprint(
    fm jsonb, body text, vault_path text, created_at timestamptz
) RETURNS text LANGUAGE sql STABLE AS $f$
    SELECT encode(sha256(convert_to(
        fm::text || E'\x1f' || COALESCE(body, '') || E'\x1f' || COALESCE(vault_path, '')
        || E'\x1f' || to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US'),
        'UTF8')), 'hex')
$f$;

-- A consolidation transaction (SET LOCAL axon.consolidating = 'on') never writes the origin.
CREATE OR REPLACE FUNCTION consolidation.guard_decisions() RETURNS trigger
LANGUAGE plpgsql AS $f$
BEGIN
    RAISE EXCEPTION 'consolidation never writes public.decisions (%)', TG_OP
        USING ERRCODE = '42501';
END
$f$;

-- The record of an act is append-only, for every role.
CREATE OR REPLACE FUNCTION consolidation.refuse_change() RETURNS trigger
LANGUAGE plpgsql AS $f$
BEGIN
    RAISE EXCEPTION 'consolidation.% is append-only (%)', TG_TABLE_NAME, TG_OP
        USING ERRCODE = '42501';
END
$f$;

CREATE TABLE IF NOT EXISTS consolidation.act (
    id              bigserial PRIMARY KEY,
    store           text NOT NULL DEFAULT 'default',
    partition       text NOT NULL,
    decider         text NOT NULL,
    group_key       text NOT NULL,
    source_set_hash text NOT NULL,
    watermark       text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS act_source_set ON consolidation.act (partition, source_set_hash);

CREATE TABLE IF NOT EXISTS consolidation.act_source (
    act_id      bigint NOT NULL REFERENCES consolidation.act (id),
    source_id   text NOT NULL,
    fingerprint text NOT NULL,
    repo        text NOT NULL,
    status      text NOT NULL,
    ts          timestamptz NOT NULL,
    git_hash    text,
    PRIMARY KEY (act_id, source_id)
);
CREATE INDEX IF NOT EXISTS act_source_source ON consolidation.act_source (source_id);

CREATE TABLE IF NOT EXISTS consolidation.act_event (
    id     bigserial PRIMARY KEY,
    act_id bigint NOT NULL REFERENCES consolidation.act (id),
    kind   text NOT NULL,
    actor  text NOT NULL,
    at     timestamptz NOT NULL DEFAULT now(),
    detail text
);
CREATE INDEX IF NOT EXISTS act_event_act ON consolidation.act_event (act_id, id);

-- Ids and the partition only: the text is read live from public.decisions.
CREATE TABLE IF NOT EXISTS consolidation.merged_item (
    id                bigserial PRIMARY KEY,
    act_id            bigint NOT NULL UNIQUE REFERENCES consolidation.act (id),
    partition         text NOT NULL,
    representative_id text NOT NULL,
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS consolidation.partition_watermark (
    id        bigserial PRIMARY KEY,
    partition text NOT NULL,
    watermark text NOT NULL,
    at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS partition_watermark_part
    ON consolidation.partition_watermark (partition, id);

CREATE OR REPLACE TRIGGER refuse_change_row
    BEFORE UPDATE OR DELETE ON consolidation.act
    FOR EACH ROW EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_truncate
    BEFORE TRUNCATE ON consolidation.act
    FOR EACH STATEMENT EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_row
    BEFORE UPDATE OR DELETE ON consolidation.act_source
    FOR EACH ROW EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_truncate
    BEFORE TRUNCATE ON consolidation.act_source
    FOR EACH STATEMENT EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_row
    BEFORE UPDATE OR DELETE ON consolidation.act_event
    FOR EACH ROW EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_truncate
    BEFORE TRUNCATE ON consolidation.act_event
    FOR EACH STATEMENT EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_row
    BEFORE UPDATE OR DELETE ON consolidation.merged_item
    FOR EACH ROW EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_truncate
    BEFORE TRUNCATE ON consolidation.merged_item
    FOR EACH STATEMENT EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_row
    BEFORE UPDATE OR DELETE ON consolidation.partition_watermark
    FOR EACH ROW EXECUTE FUNCTION consolidation.refuse_change();
CREATE OR REPLACE TRIGGER refuse_change_truncate
    BEFORE TRUNCATE ON consolidation.partition_watermark
    FOR EACH STATEMENT EXECUTE FUNCTION consolidation.refuse_change();

-- Door 2: the guard on the origin, only inside a consolidation transaction.
CREATE OR REPLACE TRIGGER consolidation_guard_row
    BEFORE INSERT OR UPDATE OR DELETE ON public.decisions
    FOR EACH ROW WHEN (current_setting('axon.consolidating', true) = 'on')
    EXECUTE FUNCTION consolidation.guard_decisions();
CREATE OR REPLACE TRIGGER consolidation_guard_truncate
    BEFORE TRUNCATE ON public.decisions
    FOR EACH STATEMENT WHEN (current_setting('axon.consolidating', true) = 'on')
    EXECUTE FUNCTION consolidation.guard_decisions();
