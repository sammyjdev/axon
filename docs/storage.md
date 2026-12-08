# Storage

AXON keeps its data in Postgres. `src/axon/store/migrations/pg/` holds the numbered
migrations; AXON applies the pending ones when it opens the store, each in one
transaction, and records each file's name without `.sql` in `schema_version`. Only AXON
from this change on refuses to open a store whose schema is newer than its own; an older
AXON opens it and fails to save.

The database is the one `AXON_PG_URL` names. The file that `AXON_CONFIG` names can name
another variable:

```toml
[storage.postgres.identities.default]
dsn_env = "MY_AXON_DSN"
```

The table is read only from the `AXON_CONFIG` file, and only when `AXON_CONFIG` is an
absolute path (`~` is expanded first). An `axon.toml` or `prometheus.toml` in the folder a
command runs in never names the database. Commands, hooks and servers need `AXON_CONFIG`
in their environment, and `identity.toml` is looked for beside that file. A server reads
the table once, at startup: restart it after a change.

`scripts/rekey_sessions.py` and `scripts/purge_test_artifacts.py` ignore the table (pass
`--pg-url`), and `scripts/axon-mirror.sh` reads `AXON_PG_URL`. Before you run any of them,
set the target explicitly.

Lessons stay in the database `AXON_LESSONS_PG_URL` names, until the store itself says
otherwise (the `store_meta` row `lessons_location`; nothing writes it yet). On the
`legacy` route every lesson operation needs the main database too, to read the route: with
that database down or newer than the code, lesson reads and writes fail.

## Upgrading past migration 0009

The first upgraded command that opens the store applies `0009`, and `0009` is one-way.
That includes `axon doctor`, `axon status`, `export`, `rekey-repo` without `--apply`,
`pending drain` with an empty spool, a hook and a server start.

1. Stop every older server and hook of every installation that shares the database (close
   the agents' sessions).
2. With them stopped, and before anything upgraded runs, back it up.
3. Read the size of the two tables that `0009` rewrites:

   ```
   SELECT count(*), pg_total_relation_size('session_note') FROM session_note;
   SELECT count(*), pg_total_relation_size('session_memory') FROM session_memory;
   ```

4. Then upgrade all of them.
5. Run the first open from the command line with servers stopped, for example
   `axon status`. Start the servers and hooks again after it.

An installation that is still older when the database has `0009` cannot save on it:

- Its failed session memories stay in `pending/` or `pending-quarantine/` under `.axon/`
  of the folder where it ran, or under `AXON_DATA_ROOT`. Keep them. After you upgrade it,
  run in each such folder `axon pending recover` (needed when `pending-quarantine/` is not
  empty), then `axon pending drain`.
- A note from it (`axon note`, or a note an agent saves through an older MCP server, such
  as `axon_capture_event`) is not spooled and is lost.

Do not roll the code back alone. Follow
[Code downgrade after 0009](#code-downgrade-after-0009).

## Code downgrade after 0009

Migration `0009_digest_natural_keys` is one-way for older code. It replaces the `md5()`
natural keys of `session_note` and `session_memory` with stored sha256 digests, and code
from before it cannot save a note or a session memory on that database any more. To go
back to older code, change the database first.

1. Stop every writer first: the MCP servers, `axon serve-http`, and every hook and command
   that could save (close the agents' sessions).
2. Make a backup of the database.
3. Run these statements in one transaction, for example with `psql -1 -f`:

```sql
DROP INDEX IF EXISTS uq_session_note_digest;
DROP INDEX IF EXISTS uq_session_memory_digest;
ALTER TABLE session_note DROP COLUMN body_digest;
ALTER TABLE session_memory DROP COLUMN summary_digest;
CREATE UNIQUE INDEX uq_session_note_natural
    ON session_note (project, md5(body), created_at);
CREATE UNIQUE INDEX uq_session_memory_natural
    ON session_memory (project, md5(summary), raw_turns, created_at)
    WHERE session_id IS NULL;
DELETE FROM schema_version WHERE version = '0009_digest_natural_keys';
```

4. Start the older code. The supported target is `0008`-aware code (add3c9b6 or later);
   return to 096c0ef9, the last commit before this change, because code before F0.4 has
   no identity and restricted-tree checks. Pre-`0008` code is already incompatible (see
   docs/USAGE_GUIDE.md, "Upgrading past migration 0008").

The last statement is what lets a later AXON come back: its next start applies `0009`
again, digests the rows the older code wrote, and ends in the same schema. Migrations
after `0009` stay applied and recorded; older code ignores what they added.

## Migration 0012: consolidation

`0012_consolidation` only creates. It adds the schema `consolidation` (the acts of
`axon consolidate`: `act`, `act_source`, `act_event`, `merged_item` and
`partition_watermark`, plus the functions `fingerprint`, `guard_decisions` and
`refuse_change`) and two guard triggers on `public.decisions`. No existing row changes.

- The tables of `consolidation` are append-only: Postgres refuses UPDATE, DELETE and
  TRUNCATE on them with SQLSTATE 42501, for every role.
- Inside a consolidation transaction (`SET LOCAL axon.consolidating = 'on'`) Postgres
  refuses any write to `public.decisions` with SQLSTATE 42501. Outside one, nothing
  changes.
- A merged item keeps only ids and the partition. Its text is read live from
  `public.decisions`, so forgetting a decision also forgets it there.

## Code downgrade after 0012

Once `0012` is applied, code from c12b086 to b0e712a refuses to open the database
(`refuse_newer_schema`). To go back to it, change the database first.

1. Stop every writer first: the MCP servers, `axon serve-http`, and every hook and
   command that could save.
2. Make a backup of the database.
3. Run these statements in one transaction, for example with `psql -1 -f`:

```sql
DROP TRIGGER IF EXISTS consolidation_guard_row ON public.decisions;
DROP TRIGGER IF EXISTS consolidation_guard_truncate ON public.decisions;
DELETE FROM schema_version WHERE version = '0012_consolidation';
```

4. Start the older code.

The schema `consolidation` and its rows stay: the acts and their undo history are not
deleted, and older code does not read them. A later AXON applies `0012` again on its
next start; every statement of it can run again, it keeps every `consolidation` row and
it creates the guard triggers again.
