#!/usr/bin/env bash
# rehearse-migration.sh --lock <path> [--database axon_rehearsal] [--check]
#
# Fase 4, S2 (crit 8): the rehearsal of the migration on a disposable database, through
# the real path: peer authentication, `axon-migrate` -> axon_migrate and `axon` -> axon_app.
# The OS user `postgres` creates and drops the database. Ten steps, each printing
# `PASS <step>` or `FAIL <step> <code>`. Only with `REHEARSAL PASS 10/10` it drops
# axon_rehearsal and writes /var/lib/axon/.rehearsal-pass with the commit of
# /opt/axon/src, which `install-axon.sh --stage activate` requires.
#
# Exit: 0 pass (or `unchanged`), 1 a step failed (the database is kept), 2 not root,
# 3 no lock file or another database name (before any connection).
set -euo pipefail

DB=axon_rehearsal
LOCK=""
CHECK=0
SRC=${AXON_SRC:-/opt/axon/src}
AXONCTL=${AXONCTL:-/opt/axon/bin/axonctl}
MARKER=${AXON_REHEARSAL_MARKER:-/var/lib/axon/.rehearsal-pass}

while [ $# -gt 0 ]; do
    case "$1" in
        --lock) LOCK=${2:-}; shift 2 ;;
        --database) DB=${2:-}; shift 2 ;;
        --check) CHECK=1; shift ;;
        *) echo "rehearse-migration: unknown argument $1" >&2; exit 1 ;;
    esac
done

if [ "$(id -u)" -ne 0 ]; then
    echo "rehearse-migration: run as root" >&2
    exit 2
fi
if [ -z "$LOCK" ] || [ ! -e "$LOCK" ]; then
    echo "rehearse-migration: lock_missing (the heavy-load lock must exist)" >&2
    exit 3
fi
if [ "$DB" != axon_rehearsal ]; then
    echo "rehearse-migration: database_refused $DB (only axon_rehearsal)" >&2
    exit 3
fi

HEAD=$(git -C "$SRC" rev-parse HEAD)
if [ "$CHECK" -eq 1 ]; then
    echo "check: would create $DB as postgres, run 10 steps as axon-migrate and axon,"
    echo "check: drop $DB on PASS and write $MARKER with ${HEAD:0:8}"
    exit 0
fi
if [ -f "$MARKER" ] && [ "$(cat "$MARKER")" = "$HEAD" ]; then
    echo "unchanged: REHEARSAL PASS already recorded for ${HEAD:0:8}"
    exit 0
fi

as_postgres() { runuser -u postgres -- "$@"; }
axon_migrate() { runuser -u axon-migrate -- env AXON_DB="$DB" "$AXONCTL" "$@"; }
# One psql session as the app role, verbose errors so the SQLSTATE is printed.
app_sql() {
    runuser -u axon -- psql -X -q -At "dbname=$DB user=axon_app" \
        -c '\set VERBOSITY verbose' -c "$1" 2>&1
}

passed=0
failed=""
pass() { echo "PASS $1"; passed=$((passed + 1)); }
fail() { echo "FAIL $1 $2"; failed="$failed $1"; }
# A command that must exit with an expected code.
expect_exit() {
    local step=$1 want=$2
    shift 2
    local got=0
    "$@" >/dev/null 2>&1 || got=$?
    if [ "$got" -eq "$want" ]; then pass "$step"; else fail "$step" "exit_$got"; fi
}
# A statement the app role must be refused with 42501.
refused() {
    local out
    out=$(app_sql "$1" || true)
    case "$out" in
        *42501*) return 0 ;;
        *) return 1 ;;
    esac
}

exists=$(as_postgres psql -X -Atc "SELECT 1 FROM pg_database WHERE datname = '$DB'")
if [ -n "$exists" ]; then
    echo "FAIL 0 database_exists"
    echo "remove it first: sudo -u postgres dropdb $DB"
    exit 1
fi
as_postgres createdb -O axon_owner "$DB"

# 1: migrate
expect_exit 1 0 axon_migrate db migrate

# 2: the 8 refusals of criterion 4, with the positive control in one session
control=$(app_sql "BEGIN;
INSERT INTO provenance.process_session
    (id, origin_agent, identity_partition, process_kind, started_at)
    VALUES ('rehearsal-control', 'rehearsal', 'personal', 'rehearsal', now());
INSERT INTO decisions (id, frontmatter, created_at, identity_partition, origin_agent,
    origin_session)
    VALUES ('dec-rehearsal', '{\"repo\": \"rehearsal\"}', now(), 'personal', 'rehearsal',
    'rehearsal-control');
SELECT 'control=' || count(*) FROM decisions WHERE identity_partition = 'personal';
ROLLBACK;" || true)
step2=ok
case "$control" in *control=1*) ;; *) step2=control ;; esac
for sql in \
    "ALTER TABLE decisions DISABLE TRIGGER ALL" \
    "SET session_replication_role = replica" \
    "TRUNCATE decisions" \
    "INSERT INTO provenance.adoption (adoption_id, identity_partition, scope, counts, os_user, terminal) VALUES ('x', 'personal', 'unscoped', '{}', 'u', 't')" \
    "DROP FUNCTION provenance.guard_item() CASCADE" \
    "CREATE TABLE public.x (i int)" \
    "SET ROLE axon_owner"; do
    refused "$sql" || step2=not_refused
done
# the two UPDATEs need a row to reach the guard: one committed row, removed after
app_sql "INSERT INTO provenance.process_session
    (id, origin_agent, identity_partition, process_kind, started_at)
    VALUES ('rehearsal-update', 'rehearsal', 'personal', 'rehearsal', now());
INSERT INTO decisions (id, frontmatter, created_at, identity_partition, origin_agent,
    origin_session) VALUES ('dec-rehearsal-u', '{}', now(), 'personal', 'rehearsal',
    'rehearsal-update');" >/dev/null || step2=setup
refused "UPDATE decisions SET identity_partition = 'client'" || step2=not_refused
refused "UPDATE decisions SET origin_agent = 'someone-else'" || step2=not_refused
app_sql "DELETE FROM decisions WHERE id = 'dec-rehearsal-u'" >/dev/null || step2=cleanup
if [ "$step2" = ok ]; then pass 2; else fail 2 "$step2"; fi

# 3: no grant missing
expect_exit 3 0 axon_migrate db status
# 4: the way back of 0015, then of 0014 (0015 goes back first)
if axon_migrate db way-back 0015 --database "$DB" >/dev/null 2>&1 \
    && axon_migrate db way-back 0014 --database "$DB" >/dev/null 2>&1; then
    pass 4
else
    fail 4 way_back
fi
# 5: the full way back of 0013, with no partitioned row
expect_exit 5 0 axon_migrate db way-back 0013 --full --database "$DB"
# 6: migrate again
expect_exit 6 0 axon_migrate db migrate
# 7: one INSERT as the app role in personal
if app_sql "INSERT INTO provenance.process_session
    (id, origin_agent, identity_partition, process_kind, started_at)
    VALUES ('rehearsal-7', 'rehearsal', 'personal', 'rehearsal', now());
INSERT INTO decisions (id, frontmatter, created_at, identity_partition, origin_agent,
    origin_session) VALUES ('dec-rehearsal-7', '{}', now(), 'personal', 'rehearsal',
    'rehearsal-7');" >/dev/null; then pass 7; else fail 7 insert; fi
# 8: --full refused with exit 4 (0015, then 0014 go back first)
axon_migrate db way-back 0015 --database "$DB" >/dev/null 2>&1 || true
axon_migrate db way-back 0014 --database "$DB" >/dev/null 2>&1 || true
expect_exit 8 4 axon_migrate db way-back 0013 --full --database "$DB"
# 9: the read-only way back
expect_exit 9 0 axon_migrate db way-back 0013 --read-only --database "$DB"
# 10: an INSERT in the older shape, refused
if refused "INSERT INTO decisions (id, frontmatter, created_at)
    VALUES ('dec-rehearsal-10', '{}', now())"; then pass 10; else fail 10 not_refused; fi

if [ "$passed" -eq 10 ]; then
    as_postgres dropdb "$DB"
    install -d -m 0751 "$(dirname "$MARKER")"
    umask 022
    printf '%s\n' "$HEAD" > "$MARKER"
    echo "REHEARSAL PASS 10/10"
    exit 0
fi
echo "REHEARSAL FAIL $passed/10 (failed:$failed)"
echo "the database is kept; remove it with: sudo -u postgres dropdb $DB"
exit 1
