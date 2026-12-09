#!/usr/bin/env bash
# postgres-config.sh [--check]
#
# Fase 4, G-1 (crit 26-27; Landing doors 1 and 2): the cluster 16/main of the AXON store.
# - conf.d: no TCP listener, small buffers and few connections;
# - pg_hba.conf: the AXON databases reached only through the socket, by peer, before the
#   default lines; pg_ident.conf: OS user `axon` -> axon_app, `axon-migrate` -> axon_migrate;
# - the systemd drop-in: MemoryHigh=384M, MemoryMax=512M.
# Postgres is restarted only when something changed. No password exists anywhere.
#
# Exit: 0 done, `unchanged` or --check; 1 the cluster is missing; 2 not root.
set -euo pipefail

SELF=postgres-config
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib.sh
. "$HERE/lib.sh"

while [ $# -gt 0 ]; do
    case "$1" in
        --check) CHECK=1; shift ;;
        *) echo "$SELF: unknown argument $1" >&2; exit 1 ;;
    esac
done
need_root

CONF=${AXON_PG_CONF:-/etc/postgresql/16/main}
UNIT=postgresql@16-main.service
DROPIN_DIR=/etc/systemd/system/$UNIT.d
HBA_LINE="local   axon,axon_rehearsal,axon_restore_test   axon_app,axon_migrate   peer map=axon"
IDENT_LINES="axon    axon            axon_app
axon    axon-migrate    axon_migrate"

if [ ! -f "$CONF/postgresql.conf" ]; then
    echo "$SELF: no cluster at $CONF (install postgresql-16 first)" >&2
    exit 1
fi

put_text "$CONF/conf.d/50-axon.conf" 0644 postgres:postgres "# AXON (Fase 4, Landing door 1)
listen_addresses = ''
shared_buffers = 128MB
max_connections = 20
work_mem = 4MB"

# pg_hba.conf: the AXON line first, so it is matched before the default `local all` lines.
hba="$CONF/pg_hba.conf"
if ! grep -qxF "$HBA_LINE" "$hba"; then
    if [ "$CHECK" -eq 1 ]; then
        note "check: would add the AXON peer line to $hba"
        CHANGED=$((CHANGED + 1))
    else
        tmp=$(mktemp "$CONF/.pg_hba.XXXXXX")
        {
            echo "# AXON (Fase 4, Landing door 2): socket only, peer, mapped OS users"
            echo "$HBA_LINE"
            cat "$hba"
        } > "$tmp"
        chown --reference="$hba" "$tmp"
        chmod --reference="$hba" "$tmp"
        mv -f "$tmp" "$hba"
        changed "added the AXON peer line to $hba"
    fi
fi

ident="$CONF/pg_ident.conf"
while IFS= read -r line; do
    if ! grep -qxF "$line" "$ident"; then
        if [ "$CHECK" -eq 1 ]; then
            note "check: would map in $ident: $line"
            CHANGED=$((CHANGED + 1))
        else
            echo "$line" >> "$ident"
            changed "mapped in $ident: $line"
        fi
    fi
done <<< "$IDENT_LINES"

before=$CHANGED
put_file "$HERE/units/$UNIT.d/50-axon-memory.conf" "$DROPIN_DIR/50-axon-memory.conf" 0644 \
    root:root
if [ "$CHANGED" -gt "$before" ] && [ "$CHECK" -eq 0 ]; then
    systemctl daemon-reload
fi

if [ "$CHANGED" -gt 0 ] && [ "$CHECK" -eq 0 ]; then
    systemctl restart "$UNIT"
    note "restarted $UNIT"
fi
finish
