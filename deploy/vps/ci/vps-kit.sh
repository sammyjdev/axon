#!/usr/bin/env bash
# vps-kit.sh <checkout> (Fase 4, crit 28): the CI job `vps-kit` on a disposable
# ubuntu-24.04 VM. It runs the server kit as root in the G-ops order and stops at the first
# step that does not hold. Nothing here runs on the VPS: the G-ops do that, by hand.
#
# The token is made here, kept in a 0600 file under a 0700 folder, and never printed.
set -euo pipefail

CHECKOUT=${1:?usage: vps-kit.sh <checkout>}
if [ "$(id -u)" -ne 0 ]; then
    echo "vps-kit: run as root" >&2
    exit 2
fi
cd /
KIT=/opt/axon/src/deploy/vps
WORK=$(mktemp -d /root/vps-kit.XXXXXX)
chmod 0700 "$WORK"
LOCK=$WORK/pesado-ok
touch "$LOCK"
URL=http://127.0.0.1:8766/mcp

step() { echo "::group::$*"; }
done_step() { echo "::endgroup::"; }
die() { echo "vps-kit: FAIL $*" >&2; exit 1; }
# run <expected substring> <command...>: the command must succeed and print that text.
expect_out() {
    local want=$1 out
    shift
    out=$("$@" 2>&1) || { printf '%s\n' "$out"; die "$* exited non-zero"; }
    printf '%s\n' "$out"
    case "$out" in *"$want"*) ;; *) die "$* did not print '$want'" ;; esac
}

step "packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq postgresql-16 postgresql-16-pgvector borgbackup borgmatic \
    python3.12-venv curl git >/dev/null
if [ ! -d /etc/postgresql/16/main ]; then
    pg_createcluster 16 main
fi
systemctl enable --now postgresql@16-main
getent group openbot >/dev/null || useradd --system --user-group --no-create-home openbot
install -d -m 0755 /opt/axon
git clone --quiet --no-hardlinks "$CHECKOUT" /opt/axon/src
git config --system --add safe.directory /opt/axon/src
done_step

step "G-1 postgres-config.sh"
"$KIT/postgres-config.sh" --check
"$KIT/postgres-config.sh"
[ -z "$(runuser -u postgres -- psql -X -Atc 'SHOW listen_addresses')" ] || die listen_addresses
expect_out "MemoryMax=536870912" systemctl show postgresql@16-main -p MemoryMax
done_step

step "G-2 users-roles.sh"
"$KIT/users-roles.sh" --check
"$KIT/users-roles.sh"
expect_out "axon_app|f|t|f|f|f" runuser -u postgres -- psql -X -Atc \
    "SELECT rolname, rolsuper, rolcanlogin, rolbypassrls, rolcreaterole, rolcreatedb
       FROM pg_roles WHERE rolname LIKE 'axon%' ORDER BY 1"
done_step

step "G-2b install-axon.sh --stage prepare"
"$KIT/install-axon.sh" --stage prepare --check
"$KIT/install-axon.sh" --stage prepare --validity-labels off
runuser -u axon -- /opt/axon/venv/bin/axon --help >/dev/null
[ "$(systemctl is-enabled axon-mcp.service || true)" = disabled ] || die "axon-mcp enabled by prepare"
expect_out "applied 0, pending 14" sh -c \
    'runuser -u axon-migrate -- /opt/axon/bin/axonctl db status || true'
done_step

step "systemd-analyze verify"
systemd-analyze verify /etc/systemd/system/axon-mcp.service \
    /etc/systemd/system/axon-dump.service /etc/systemd/system/axon-dump.timer \
    /etc/systemd/system/axon-watch.service /etc/systemd/system/axon-watch.timer \
    postgresql@16-main.service
done_step

step "G-3 rehearse-migration.sh"
"$KIT/rehearse-migration.sh" --lock "$LOCK" --check
expect_out "REHEARSAL PASS 10/10" "$KIT/rehearse-migration.sh" --lock "$LOCK"
done_step

step "G-4 credential and activate"
(
    umask 077
    install -d -m 0700 /etc/credstore.encrypted
    openssl rand -hex 32 | systemd-creds encrypt --name=axon-mcp-token - \
        /etc/credstore.encrypted/axon-mcp-token
)
"$KIT/install-axon.sh" --stage activate --check
"$KIT/install-axon.sh" --stage activate
expect_out "applied 14, pending 0" runuser -u axon-migrate -- /opt/axon/bin/axonctl db status
for _ in $(seq 1 30); do
    code=$(curl -s -o /dev/null -w '%{http_code}' -X POST "$URL" || true)
    [ "$code" = 401 ] && break
    sleep 1
done
[ "$code" = 401 ] || die "no token -> $code, not 401"
done_step

# The header file holds the token; it never reaches the terminal.
HEADER=$WORK/auth-header
(
    umask 077
    printf 'Authorization: Bearer %s\n' \
        "$(systemd-creds decrypt /etc/credstore.encrypted/axon-mcp-token -)" > "$HEADER"
)
mcp() {
    curl -s -H @"$HEADER" -H 'Content-Type: application/json' \
        -H 'Accept: application/json, text/event-stream' -w '\n%{http_code}' \
        -X POST "$URL" -d "$1"
}
call_ok() {
    local name=$1 args=$2 out
    out=$(mcp "{\"jsonrpc\":\"2.0\",\"id\":2,\"method\":\"tools/call\",\"params\":{\"name\":\"$name\",\"arguments\":$args}}")
    [ "$(printf '%s' "$out" | tail -1)" = 200 ] || die "$name http $(printf '%s' "$out" | tail -1)"
    printf '%s' "$out" | head -n -1 | python3 -I -c '
import json, sys
result = json.load(sys.stdin)["result"]
if result.get("isError"):
    sys.exit("tool error: " + result["content"][0]["text"])
print(result["content"][0]["text"])'
}

step "MCP initialize with the token"
out=$(mcp '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"vps-kit","version":"0"}}}')
[ "$(printf '%s' "$out" | tail -1)" = 200 ] || die "initialize -> $(printf '%s' "$out" | tail -1)"
done_step

step "restart Postgres, then axon-mcp; axon_health"
systemctl restart postgresql@16-main
systemctl restart axon-mcp
for _ in $(seq 1 30); do
    # A subshell: a failed try must not reach `die` of this shell.
    if (call_ok axon_health '{}') >/dev/null 2>&1; then break; fi
    sleep 1
done
call_ok axon_health '{}'
done_step

step "axon_remember and axon_forget"
first=$(call_ok axon_remember '{"text":"Prefere o digest em pt-BR"}')
call_ok axon_remember '{"text":"Status 2026-12-08: kit de servidor testado"}'
gone=$(call_ok axon_remember '{"text":"Esta memoria sera esquecida"}')
case "$first" in "remembered dec-"*) ;; *) die "remember -> $first" ;; esac
call_ok axon_forget "{\"id\":\"${gone#remembered }\"}"
done_step

step "axon-dump.service and borgmatic create"
systemctl start axon-dump.service
ls /var/backups/axon
[ "$(find /var/backups/axon -name 'axon-*.dump' | wc -l)" -eq 1 ] || die "no dump pair"
BORG_CONFIG=$WORK/borgmatic.yaml
cat > "$BORG_CONFIG" <<CONFIG
source_directories:
    - /var/backups/axon
repositories:
    - path: $WORK/borg
      label: ci
keep_daily: 7
keep_weekly: 4
keep_monthly: 6
CONFIG
borgmatic --config "$BORG_CONFIG" rcreate --encryption none
borgmatic --config "$BORG_CONFIG" create
done_step

step "G-8 restore-proof.sh"
"$KIT/restore-proof.sh" --lock "$LOCK" --config "$BORG_CONFIG" --check
expect_out "RESTORE PROOF PASS" "$KIT/restore-proof.sh" --lock "$LOCK" --config "$BORG_CONFIG"
[ -z "$(find /var/tmp -maxdepth 1 -name 'axon-restore-*')" ] || die "restore folder left"
done_step

step "axon-watch.service"
systemctl start axon-watch.service
watch_file=$(find /var/lib/axon/reports -name 'watch-*.jsonl' | head -1)
[ -n "$watch_file" ] || die "no watch line"
python3 -I - "$watch_file" <<'CHECK'
import json, sys
lines = open(sys.argv[1]).read().splitlines()
assert len(lines) == 1, len(lines)
line = json.loads(lines[0])
assert set(line["services"]) == {
    "openbot.service", "axon-mcp.service", "postgresql@16-main.service"}, line["services"]
assert line["services"]["axon-mcp.service"]["active_state"] == "active"
assert line["mem_total_kb"] > 0
print("watch line ok")
CHECK
done_step

step "export openbot-memories"
runuser -u axon -- /opt/axon/bin/axonctl export openbot-memories --agent nora --origin nora \
    --since 2000-01-01 --out /var/lib/axon/import/vps-kit.jsonl
[ "$(stat -c '%a' /var/lib/axon/import/vps-kit.jsonl)" = 600 ] || die "export not 0600"
[ "$(wc -l < /var/lib/axon/import/vps-kit.jsonl)" -eq 2 ] || die "export lines"
done_step

step "rollback.sh, then a second run of each script"
"$KIT/rollback.sh" --check
"$KIT/rollback.sh"
[ "$(systemctl is-active axon-mcp.service || true)" = inactive ] || die "axon-mcp still active"
expect_out unchanged "$KIT/postgres-config.sh"
expect_out unchanged "$KIT/users-roles.sh"
expect_out unchanged "$KIT/install-axon.sh" --stage prepare --validity-labels off
expect_out unchanged "$KIT/rehearse-migration.sh" --lock "$LOCK"
expect_out unchanged "$KIT/restore-proof.sh" --lock "$LOCK" --config "$BORG_CONFIG"
expect_out unchanged "$KIT/rollback.sh"
runuser -u postgres -- psql -X -Atc "SELECT datname FROM pg_database WHERE datname = 'axon'" \
    | grep -qx axon || die "rollback dropped the database"
done_step

rm -rf "$WORK"
echo "VPS KIT PASS"
