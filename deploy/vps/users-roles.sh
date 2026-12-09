#!/usr/bin/env bash
# users-roles.sh [--check]
#
# Fase 4, G-2 (crit 26; Landing door 2): the OS users `axon` and `axon-migrate` (system
# users with no shell), the roles of sql/roles.sql, and the database `axon` owned by
# axon_owner. The OS user `postgres` runs the SQL. No password is set or printed.
#
# Exit: 0 done, `unchanged` or --check; 1 Postgres is not reachable; 2 not root.
set -euo pipefail

SELF=users-roles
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

as_postgres() { runuser -u postgres -- "$@"; }
psql_at() { as_postgres psql -X -q -At -v ON_ERROR_STOP=1 "$@"; }

for user in axon axon-migrate; do
    if ! getent passwd "$user" >/dev/null; then
        if [ "$CHECK" -eq 1 ]; then
            note "check: would add the system user $user"
            CHANGED=$((CHANGED + 1))
        else
            useradd --system --user-group --shell /usr/sbin/nologin \
                --home-dir /nonexistent --no-create-home "$user"
            changed "added the system user $user"
        fi
    fi
done

state() {
    # rolpassword is only in pg_authid; rolconfig only in pg_roles.
    psql_at -c "SELECT string_agg(concat_ws('|', a.rolname, a.rolsuper, a.rolcanlogin,
        a.rolbypassrls, a.rolcreaterole, a.rolcreatedb, a.rolpassword IS NOT NULL,
        array_to_string(r.rolconfig, ',')), ';' ORDER BY a.rolname)
        FROM pg_authid a JOIN pg_roles r ON r.oid = a.oid WHERE a.rolname LIKE 'axon%'" \
        -c "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid
        JOIN pg_roles u ON u.oid = m.member WHERE r.rolname = 'axon_owner'
        AND u.rolname = 'axon_migrate' AND NOT m.inherit_option AND m.set_option"
}

if ! psql_at -c "SELECT 1" >/dev/null; then
    echo "$SELF: Postgres is not reachable as postgres" >&2
    exit 1
fi

before=$(state | tr "\n" " ")
if [ "$CHECK" -eq 1 ]; then
    note "check: would apply sql/roles.sql (roles now: ${before:-none})"
else
    psql_at -f "$HERE/sql/roles.sql" >/dev/null
    after=$(state | tr "\n" " ")
    if [ "$before" != "$after" ]; then
        changed "roles applied (axon_owner, axon_migrate, axon_app)"
    fi
fi

owner=$(psql_at -c "SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname = 'axon'")
if [ -z "$owner" ]; then
    if [ "$CHECK" -eq 1 ]; then
        note "check: would create the database axon owned by axon_owner"
        CHANGED=$((CHANGED + 1))
    else
        as_postgres createdb --owner=axon_owner axon
        changed "created the database axon owned by axon_owner"
    fi
elif [ "$owner" != axon_owner ]; then
    echo "$SELF: the database axon exists owned by $owner, not axon_owner" >&2
    exit 1
fi
finish
