# Storage

AXON keeps its data in Postgres. `src/axon/store/migrations/pg/` holds the numbered
migrations; AXON applies the pending ones when it opens the store, each in one
transaction, and records each file's name without `.sql` in `schema_version`. An AXON
that is older than the store's schema refuses to open it.

The database is the one `AXON_PG_URL` names. `axon.toml` can name another variable:

```toml
[storage.postgres.identities.default]
dsn_env = "MY_AXON_DSN"
```

Lessons stay in the database `AXON_LESSONS_PG_URL` names, until the store itself says
otherwise (the `store_meta` row `lessons_location`; nothing writes it yet).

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
