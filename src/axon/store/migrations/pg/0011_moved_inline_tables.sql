-- 0011_moved_inline_tables (F1.1a): the tables that repositories used to create in code.
-- Same shapes, and a no-op on a database that already has them.

CREATE TABLE IF NOT EXISTS decisions (
    id          text PRIMARY KEY,
    frontmatter jsonb NOT NULL,
    body        text,
    vault_path  text,
    created_at  timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_decisions_fm ON decisions USING gin (frontmatter);

CREATE TABLE IF NOT EXISTS adr (
    id         bigserial PRIMARY KEY,
    project    text NOT NULL,
    title      text NOT NULL,
    context    text NOT NULL,
    decision   text NOT NULL,
    rationale  text NOT NULL,
    created_at timestamptz NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_adr_project_title_created
    ON adr (project, title, created_at);
-- Its own statement: a column declared in CREATE TABLE IF NOT EXISTS never reaches a
-- table that is already there. Existing rows backfill to 'llm-inferred': provenance was
-- never recorded, so it cannot be recovered, and over-labelling a human ADR is far
-- cheaper than passing a poisoned inferred one off as authored.
ALTER TABLE adr
    ADD COLUMN IF NOT EXISTS provenance text NOT NULL DEFAULT 'llm-inferred';

CREATE TABLE IF NOT EXISTS failure_record (
    id              bigserial PRIMARY KEY,
    project         text NOT NULL,
    operation       text NOT NULL,
    error_message   text NOT NULL,
    probable_cause  text NOT NULL,
    tags_json       text NOT NULL,
    created_at      timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS outcome_record (
    id          bigserial PRIMARY KEY,
    project     text NOT NULL,
    context     text NOT NULL,
    summary     text NOT NULL,
    outcome     text NOT NULL,
    tags_json   text NOT NULL,
    created_at  timestamptz NOT NULL
);
