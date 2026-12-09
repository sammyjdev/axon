#!/usr/bin/env bash
# restore-proof.sh --lock <path> [--database axon_restore_test] [--config <borgmatic.yaml>]
#                  [--check]
#
# Fase 4, G-8 (crit 29; door 6): the newest dump, taken back out of borg, restored and
# compared with its manifest. It never opens the database `axon`.
#   step 1: borgmatic extract of var/backups/axon into a new /var/tmp/axon-restore-XXXX,
#           given to axon-migrate (0700);
#   step 2: the newest dump's sha256 against its manifest;
#   step 3: axon_restore_test created owned by axon_owner (as postgres), then
#           pg_restore --exit-on-error --role=axon_owner as axon-migrate;
#   step 4: axon db verify-restore;
#   step 5: as axon, axon pilot r11 --project openbot-nora on it, with a count > 0;
#   step 6: drop axon_restore_test (as postgres) and remove the folder;
#   step 7: RESTORE PROOF PASS <manifest sha8>.
# On a FAIL the database and the folder are kept, and the two removal commands printed.
#
# Exit: 0 pass (or `unchanged`, or --check); 1 a step failed; 2 not root; 3 no lock file
# or another database name (before any connection).
set -euo pipefail

SELF=restore-proof
DB=axon_restore_test
LOCK=""
CHECK=0
BORG_CONFIG=""
AXONCTL=${AXONCTL:-/opt/axon/bin/axonctl}
BACKUPS=${AXON_BACKUPS:-/var/backups/axon}
MARKER=${AXON_RESTORE_MARKER:-/var/lib/axon/.restore-proof-pass}

while [ $# -gt 0 ]; do
    case "$1" in
        --lock) LOCK=${2:-}; shift 2 ;;
        --database) DB=${2:-}; shift 2 ;;
        --config) BORG_CONFIG=${2:-}; shift 2 ;;
        --check) CHECK=1; shift ;;
        *) echo "$SELF: unknown argument $1" >&2; exit 1 ;;
    esac
done
if [ "$(id -u)" -ne 0 ]; then
    echo "$SELF: run as root" >&2
    exit 2
fi
if [ -z "$LOCK" ] || [ ! -e "$LOCK" ]; then
    echo "$SELF: lock_missing (the heavy-load lock must exist)" >&2
    exit 3
fi
if [ "$DB" != axon_restore_test ]; then
    echo "$SELF: database_refused $DB (only axon_restore_test)" >&2
    exit 3
fi

newest_local=$(find "$BACKUPS" -maxdepth 1 -name 'axon-*.manifest.json' 2>/dev/null | sort | tail -1)
local_sha=""
if [ -n "$newest_local" ]; then
    local_sha=$(sha256sum "$newest_local" | cut -c1-64)
fi
if [ "$CHECK" -eq 1 ]; then
    echo "check: would extract var/backups/axon from the latest borg archive, restore the"
    echo "check: newest dump into $DB as axon-migrate, verify it, then drop $DB"
    exit 0
fi
if [ -n "$local_sha" ] && [ -f "$MARKER" ] && [ "$(cat "$MARKER")" = "$local_sha" ]; then
    echo "unchanged: RESTORE PROOF PASS already recorded for ${local_sha:0:8}"
    exit 0
fi

cd /
as_postgres() { runuser -u postgres -- "$@"; }
borg_args=()
if [ -n "$BORG_CONFIG" ]; then
    borg_args=(--config "$BORG_CONFIG")
fi

exists=$(as_postgres psql -X -Atc "SELECT 1 FROM pg_database WHERE datname = '$DB'")
if [ -n "$exists" ]; then
    echo "FAIL 0 database_exists"
    echo "remove it first: sudo -u postgres dropdb $DB"
    exit 1
fi

WORK=$(mktemp -d /var/tmp/axon-restore-XXXX)
fail() {
    echo "FAIL $1 $2"
    echo "kept for inspection; remove with:"
    echo "  sudo -u postgres dropdb --if-exists $DB"
    echo "  sudo rm -rf $WORK"
    exit 1
}

# step 1
if ! borgmatic "${borg_args[@]}" extract --archive latest --path var/backups/axon \
    --destination "$WORK" >/dev/null 2>&1; then
    fail 1 borgmatic_extract
fi
chown -R axon-migrate:axon-migrate "$WORK"
chmod 0700 "$WORK"
manifest=$(find "$WORK" -name 'axon-*.manifest.json' | sort | tail -1)
[ -n "$manifest" ] || fail 1 no_manifest
proof_sha=$(sha256sum "$manifest" | cut -c1-64)
echo "PASS 1"

# step 2
dump_name=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["dump"])' \
    "$manifest") || fail 2 manifest_unreadable
want=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["sha256"])' \
    "$manifest") || fail 2 manifest_unreadable
dump="$(dirname "$manifest")/$dump_name"
[ -f "$dump" ] || fail 2 dump_missing
got=$(sha256sum "$dump" | cut -c1-64)
[ "$got" = "$want" ] || fail 2 sha256_differs
echo "PASS 2"

# step 3
as_postgres createdb --owner=axon_owner "$DB" || fail 3 createdb
if ! runuser -u axon-migrate -- pg_restore --exit-on-error --role=axon_owner \
    --dbname="dbname=$DB user=axon_migrate" "$dump" >/dev/null 2>&1; then
    fail 3 pg_restore
fi
echo "PASS 3"

# step 4
if ! runuser -u axon-migrate -- env AXON_DB="$DB" "$AXONCTL" db verify-restore \
    --manifest "$manifest" --database "$DB"; then
    fail 4 verify_restore
fi
echo "PASS 4"

# step 5
r11=$(runuser -u axon -- env AXON_DB="$DB" "$AXONCTL" pilot r11 \
    --project openbot-nora 2>/dev/null) || fail 5 r11
count=$(printf '%s' "$r11" | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["decisions"])') \
    || fail 5 r11_unreadable
[ "$count" -gt 0 ] || fail 5 r11_empty
echo "PASS 5"

# step 6
as_postgres dropdb "$DB" || fail 6 dropdb
rm -rf "$WORK"
echo "PASS 6"

# step 7: the marker names the dump that was restored (Rita F2). When the newest local
# manifest is newer than the borg archive, a later run proves that one too.
echo "$proof_sha" > "$MARKER"
if [ -n "$local_sha" ] && [ "$local_sha" != "$proof_sha" ]; then
    echo "note: the newest local dump (${local_sha:0:8}) is newer than the restored one"
fi
echo "RESTORE PROOF PASS ${proof_sha:0:8}"
