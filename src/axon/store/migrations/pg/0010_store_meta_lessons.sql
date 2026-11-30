-- 0010_store_meta_lessons (F1.1a): what a store says about itself, and a lessons table
-- in the identity database.
--
-- `store_meta` holds administrative rows only, never data and never a schema version.
-- No row `lessons_location` means the legacy route: lessons stay in the database named
-- by AXON_LESSONS_PG_URL and the table below stays empty. When that variable names this
-- same database, the table is already here and is kept.

CREATE TABLE IF NOT EXISTS store_meta (
    key   text NOT NULL PRIMARY KEY,
    value text NOT NULL
);

CREATE TABLE IF NOT EXISTS lessons (
    id          uuid PRIMARY KEY,
    kind        text NOT NULL,
    triggers    text[] NOT NULL,
    mistake     text NOT NULL,
    tell        text NOT NULL,
    fix         text NOT NULL,
    source      text NOT NULL,
    created_at  timestamptz NOT NULL,
    retrieved_count   integer NOT NULL DEFAULT 0,
    last_retrieved_at timestamptz
);
ALTER TABLE lessons ADD COLUMN IF NOT EXISTS retrieved_count integer NOT NULL DEFAULT 0;
ALTER TABLE lessons ADD COLUMN IF NOT EXISTS last_retrieved_at timestamptz;
