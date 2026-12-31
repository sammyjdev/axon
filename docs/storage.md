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

## Migration 0013: partition and provenance

`0013_partition_provenance` only adds. No row is filled in, no column changes, nothing is
deleted, and every statement can run again.

- Five nullable `text` columns on the 12 item tables (`decisions`, `adr`, `sessions`,
  `session_memory`, `session_note`, `code_change`, `failure_record`, `outcome_record`,
  `activity_sessions`, `activity_events`, `activity_evidence_links`, `lessons`):
  `identity_partition` (`client`, `employer` or `personal`), `origin_agent`,
  `origin_session`, `origin_commit` and `source_session`. `origin_session` is a foreign
  key to `provenance.process_session`. `consolidation.act` gets `identity_partition`.
- The schema `provenance`: `process_session` (one row per AXON process that stored an
  item) and `adoption` (one row per database per run of `axon partition adopt-legacy`).
  Both are append-only.
- The guard, `provenance.guard_item`, a trigger on each item table, enabled ALWAYS so
  it fires with `session_replication_role = replica` too. Postgres refuses with SQLSTATE
  42501, the code in HINT:
  - an INSERT whose partition is not one of the three, or that declares no origin;
  - an UPDATE that changes the partition or the origin of a row that has an origin;
  - an UPDATE or DELETE of a row without an origin (a legacy row), except the two
    retrieval counters of `lessons`, and the partition set once from NULL in the
    transaction of its `provenance.adoption` row.

A row written before `0013` keeps NULL in the five columns: a legacy row. No read returns
it until a person adopts its project with `axon partition adopt-legacy`, and no write
changes it.

The origin is declared, not authenticated: `AXON_AGENT` says who wrote an item, and no
rule of search, validity or consolidation reads it. The guard stops every AXON path and
any SQL that forgets the partition. It is no boundary against a role that can drop or
disable a trigger, or write an adoption row by hand: the role of the CI and of the
compose file owns the tables. A role of its own comes with Fase 4.

On the `legacy` lessons route, `LessonStore.init` gives the lessons database the same
columns, the schema `provenance` and the same guard (`legacy_lessons_0013.sql`).

### Adopting legacy rows: `axon partition adopt-legacy`

```bash
axon partition adopt-legacy --partition personal --project my-side-project
axon partition adopt-legacy --partition personal --unscoped
```

A person runs it at a terminal: it refuses (`not_interactive`) when stdin or stdout is not
a terminal. It takes exactly one scope: `--project <name>`, the legacy rows of that
project, or `--unscoped`, the legacy rows with no project (code changes and lessons have
no project, so only `--unscoped` reaches them). It prints the legacy rows per table, then
asks the person to type the partition again; anything else refuses (`not_confirmed`) and
changes nothing. A project listed in `work_projects` is adopted only into `employer`
(`work_project`).

In each database, one transaction writes the `provenance.adoption` row (partition, scope,
counts, OS user, terminal) and then sets `identity_partition` on the rows. The guard
accepts the change from NULL only with that row in the same transaction. The store goes
first, the `legacy` lessons database second, with the same `adoption_id`. A run stopped
between the two leaves the remaining lessons unreadable, which is closed, and running the
same command again adopts them. With nothing to adopt it prints `0 rows changed` and
writes no row.

Adoption sets the partition and nothing else. The origin stays NULL: an adopted row stays
read-only under the guard, and every read delivers it marked `[origin unknown]`. Adoption
deletes nothing and has no way back in AXON: the `provenance.adoption` row records which
rows were adopted, when and by whom.

## Code downgrade after 0013

Once `0013` is applied, code from c12b086 to f65a928 refuses to open the store
(`refuse_newer_schema`). There are two ways back. Both keep every column, the schema
`provenance`, every index and every row: nothing is deleted but rows of metadata. Both
open reads across partitions to the older binary, which has no partition filter: it
reads every partition and every legacy item. After Fase 4, both are G-ops. With data in
partitions, the fix of a bad release is a release forward, not a way back. To go further
back than `0012`, run a way back of `0013` first.

1. Stop every writer first: the MCP servers, `axon serve-http`, and every hook and
   command that could save.
2. Make a backup of each database: the store and, on the `legacy` lessons route, the
   database `AXON_LESSONS_PG_URL` names.

### Read-only way back (the default)

Run this block once in each database (the same database once when both URLs name it),
for example with `psql -1 -f`. It deletes only the rows that say `0013` is applied.

```sql
DELETE FROM provenance.applied WHERE version = '0013_partition_provenance';
DO $$
BEGIN
    IF to_regclass('public.schema_version') IS NOT NULL THEN
        DELETE FROM public.schema_version WHERE version = '0013_partition_provenance';
    END IF;
END $$;
```

The guard stays. The older binary opens the store and reads, but it writes nothing and
changes nothing: Postgres refuses its INSERT, which has no partition, and every UPDATE
or DELETE of a row, with SQLSTATE 42501. Only the retrieval counters of a lesson still
count. A later AXON applies `0013` again on its next start and writes are back.

### Full way back

Only when neither database holds a partitioned row. First run this check in both
databases. It changes nothing and raises when an item table of that database holds a
row with a partition; if it raises in either, stop here.

```sql
DO $$
DECLARE
    t text;
    n bigint;
BEGIN
    FOREACH t IN ARRAY ARRAY[
        'decisions', 'adr', 'sessions', 'session_memory', 'session_note', 'code_change',
        'failure_record', 'outcome_record', 'activity_sessions', 'activity_events',
        'activity_evidence_links', 'lessons'] LOOP
        IF to_regclass(format('public.%I', t)) IS NOT NULL THEN
            EXECUTE format(
                'SELECT count(*) FROM public.%I WHERE identity_partition IS NOT NULL', t)
                INTO n;
            IF n > 0 THEN
                RAISE EXCEPTION 'full way back refused: % has % partitioned row(s)', t, n;
            END IF;
        END IF;
    END LOOP;
END $$;
```

Then run this block in each database. It checks again, and raises and changes nothing
when a partitioned row is there. Without one it drops the guard triggers and the rows
that say `0013` is applied.

```sql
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
```

The older binary then writes in its own shape: a new row has NULL in the five columns, a
legacy row, which no read of this code returns until it is adopted. A later AXON
applies `0013` again and the guard is back.

## Roles of the store (Fase 4)

On a server, three roles keep the service from the powers of an owner:

- `axon_owner`, `NOLOGIN`: owns every schema, table, function and trigger.
- `axon_migrate`, `LOGIN`, a member of `axon_owner` `WITH INHERIT FALSE, SET TRUE`: it has
  none of the owner's privileges until it runs `SET ROLE axon_owner`.
- `axon_app`, `LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS`, with
  `statement_timeout = '10s'`: the role of the service. It owns nothing.

`axon db migrate`, run as the migrate role with `AXON_OWNER_ROLE` set, runs `SET ROLE` to
that role before the first file, so every object it creates belongs to the owner. With
`AXON_APP_ROLE` set it then applies `src/axon/store/migrations/grants.sql`:
`SELECT, INSERT, UPDATE, DELETE` on the tables of `public` and `consolidation` except
`schema_version`; `SELECT` on `schema_version`, `provenance.adoption` and
`provenance.applied`; `INSERT, SELECT` on `provenance.process_session`; `USAGE` on the
three schemas and `USAGE, SELECT` on their sequences; and `EXECUTE` on
`provenance.adopt_legacy` to the login role that ran it. No `TRUNCATE`, `REFERENCES`,
`TRIGGER`, `CREATE` or membership. `axon db status` prints the applied and pending
versions and each missing or excess grant; it exits 0 with none, 3 otherwise.

The migrate role holds the owner `WITH INHERIT FALSE`, so on its own it reads nothing.
With `AXON_OWNER_ROLE` set, a login that is a member of that role and no superuser runs
`SET ROLE` to it on the store's own connections (`axon db status`, opening the store,
`axon partition adopt-legacy`). The app role is no member and stays itself.

The service runs with `AXON_MIGRATE_ON_OPEN=0`: it opens the store with no DDL, and a
pending migration is refused with `schema_behind` (CLI exit 2, the MCP tool's error) and
nothing is written. Without the variable every process migrates on open, as before.

Postgres refuses the app role, with SQLSTATE 42501, an UPDATE of a partition or an origin,
`ALTER TABLE ... DISABLE TRIGGER`, `SET session_replication_role`, `TRUNCATE`, an INSERT
into `provenance.adoption`, `DROP FUNCTION provenance.guard_item`, `CREATE TABLE` and
`SET ROLE axon_owner`.

### Migration 0014: adoption by the owner

`0014_adopt_definer` only adds `provenance.adopt_legacy(partition, project, unscoped,
adoption_id, os_user, tty)`, `SECURITY DEFINER` with `search_path` fixed and `EXECUTE`
revoked from `PUBLIC`. With `AXON_OWNER_ROLE` set, `axon partition adopt-legacy` calls it:
in one transaction it counts the legacy rows of the scope, writes the `provenance.adoption`
row and sets their partition, with the rules above. The app role calling it gets 42501.

### Migration 0015: the digest that `remember` looks up (dec-141)

`0015_fold_digest` adds the nullable column `decisions.fold_digest` and the index
`decisions_fold_digest_idx (fold_digest, identity_partition, (frontmatter->>'repo'))`. It
reads and changes no row. The value is the sha256, in hex, of `fold(body).strip()`
(`axon.store.memory.fold_digest`, the one definition); every writer of `decisions` stores
it: `remember`, the import of OpenBot memories (digest of the full text), `save_decision`
(also on its update) and `add_decision`.

`remember` reads only the rows of the project and partition with the same digest or with
no digest yet, in id order, and still decides the equality of the folded text in Python,
so the answer is the one a read of every row gave. In the same transaction it fills up to
1,000 rows of the same project and partition that have an origin and no digest, in id
order, with `fold_digest IS NULL` in the UPDATE so a value written meanwhile is kept.
Rows without an origin are never filled:
the guard of 0013 keeps them read-only, and the lookup keeps reading them.

### Ways back as commands

After Fase 4 a way back on a server is a G-ops, run as the migrate role:

```bash
axon db way-back 0015 --database axon
axon db way-back 0014 --database axon
axon db way-back 0013 --read-only --database axon
axon db way-back 0013 --full --database axon
```

Each runs its block in one transaction, as `AXON_OWNER_ROLE` when set. `0015` drops
`decisions_fold_digest_idx`, the column `fold_digest` and its `schema_version` row; no
other column or row changes, and `axon db migrate` brings it back with every digest NULL.
`0014` drops
`provenance.adopt_legacy` and its `schema_version` row; no table or row changes. `0013`
runs the block of "Code downgrade after 0013" (`src/axon/store/migrations/wayback/` holds
the same text). The commands exit 3 before connecting when `--database` is not the DSN's
database, 4 with `full_way_back_refused <table> <n>` when `--full` finds a partitioned row,
and 5 with `way_back_order` when `0014` is asked while `0015` is applied, or `0013` while
`0014` or `0015` is: `0015` goes back first, then `0014`.

## Dump, restore check and agent memories (Fase 4)

`axon db dump --out <dir>` opens one REPEATABLE READ transaction, exports its snapshot,
computes the manifest in it and runs `pg_dump -Fc --snapshot=<id>`, so both see the same
data. `axon-<UTC>.manifest.json` holds, per table of `public`, `consolidation` and
`provenance`, the row count and the md5 of the primary keys in order, and per item table
the rows per `identity_partition`; it also names the dump and its sha256. The manifest is
written last, so a pair is complete when it exists. The 7 newest complete pairs are kept,
and an older pair is deleted only after the new one is complete. A failed `pg_dump`
deletes its partial file, keeps the old pairs and exits 1. The password of the DSN goes to
`pg_dump` through `PGPASSWORD`, never on its command line. The daily report
`<AXON_ENGINE>/reports/daily-<UTC date>.json` holds the rows per partition and the R11 counts
of the `openbot-*` projects of the process partition: numbers, no text.

`axon db verify-restore --manifest <m> --database axon_restore_test` recomputes the manifest
on a restored copy and prints `RESTORE MATCH <n> tables`, or `DIFFERS <table>` per table
and exit 1. Any other database name exits 3 before connecting. CI dumps a seeded database
as the app role, restores it as the migrate role with `pg_restore --exit-on-error
--role=<owner>`, and checks both the match and one deleted row.

An agent's memories are decisions of `openbot-<agent>`:

- `axon openbot export-native --transcripts <dir>` reads the newest transcript: the last
  `<openbot_saved_memories>` block and the `openbot.search_memories` results after it,
  merged by id, as JSONL on stdout; stderr gets only `exported <n> of <N>`. When n is not
  the N of "You have N saved memories", or there is no block, it exits 4 `partial_export`
  and writes nothing. It never connects to the database.
- `axon import openbot-memories --agent <a> <file>` (with `AXON_AGENT=import-openbot`) stores
  each line once, status `active`, `source_session` `openbot-memory:<id>`; a second run
  imports 0; `--exclude-id` leaves an item out. `--check --terms <file>` writes nothing and
  prints each item with `MATCH <id> <term>` for the terms it holds as whole words.
  `deploy/vps/triagem-termos.txt` ships generic words only.
- `axon export openbot-memories --agent <a> --origin <o> --since <ts> --out <file>` is the
  way back: a new 0600 JSONL file, `exported <n>` and an id and sha8 per item on stdout.
- Every write of a memory (`axon_remember` and the import) runs, before any connection:
  `empty_text`, then `secret_detected`, then `text_too_long` above `AXON_MEMORY_MAX_CHARS`
  (default 2000; 250 to 2000; anything else is `invalid_memory_limit`). `body` holds the
  whole text and the `summary` of the frontmatter its first 250 characters. The import
  prints `refused <id> <sha8> <code>` and goes on with the next item; memories already
  stored are never changed. No migration: `body` was always text of any length.
- `axon.store.secret_filter` refuses a text holding a labeled value of 8+ characters with a
  letter and a digit (`password: ...`, `token=...`, `senha: ...`), a URL with a password, a Bearer value, a JWT, a private key
  block or a key of a known prefix (OpenAI, Stripe, GitHub, GitLab, npm, Hugging Face,
  Groq, Slack, AWS, Google, SendGrid, Linear, Notion). It does not catch a password with no
  label and no known shape, one shorter than 8 characters, one made only of letters, or one
  whose label is cut from the `:` or `=` by other words (`senha do banco: ...`, `password
  for prod = ...`); a text above 8,000 characters (4x the default limit) is refused as
  `text_too_long` before the filter reads it. Catching anything random would refuse commits, ids and hashes. It lowers the risk; it
  does not guarantee that no secret is stored.
- `axon pilot r11 --project <p>` prints the decisions and the dated-status ones (a date or a
  status word, `axon.openbot.rules.is_dated_status`) in total, per origin and per day.
