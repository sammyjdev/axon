#!/usr/bin/env bash
# axon-watch.sh [--check] (Fase 4, crit 27): one line of numbers per run, appended to
# /var/lib/axon/reports/watch-<UTC date>.jsonl. For openbot.service, axon-mcp.service and
# postgresql@16-main.service: ActiveState, NRestarts, InvocationID, memory.current and the
# memory.events counters; MemAvailable and MemTotal; the versions of the held packages.
# No text of a memory, an item or a log line is read. It runs as `axon` from
# axon-watch.timer, or as root by hand; --check prints the line and writes nothing.
#
# Exit: 0 written (or --check); 2 neither root nor axon.
set -euo pipefail

CHECK=0
while [ $# -gt 0 ]; do
    case "$1" in
        --check) CHECK=1; shift ;;
        *) echo "axon-watch: unknown argument $1" >&2; exit 1 ;;
    esac
done
if [ "$(id -u)" -ne 0 ] && [ "$(id -un)" != axon ]; then
    echo "axon-watch: run as root or axon" >&2
    exit 2
fi

REPORTS=${AXON_WATCH_REPORTS:-/var/lib/axon/reports}
SERVICES="openbot.service axon-mcp.service postgresql@16-main.service"
HELD="postgresql-16 postgresql-16-pgvector postgresql-common libpq5 python3.12 python3.12-minimal libpython3.12-stdlib"

service_line() {
    local unit=$1 props cgroup current events
    props=$(systemctl show "$unit" -p ActiveState -p NRestarts -p InvocationID -p ControlGroup \
        2>/dev/null || true)
    cgroup=$(printf '%s\n' "$props" | sed -n 's/^ControlGroup=//p')
    current=""
    events=""
    if [ -n "$cgroup" ] && [ -r "/sys/fs/cgroup$cgroup/memory.current" ]; then
        current=$(cat "/sys/fs/cgroup$cgroup/memory.current")
        events=$(tr '\n' ',' < "/sys/fs/cgroup$cgroup/memory.events")
    fi
    printf '%s\t%s\t%s\t%s\n' "$unit" "$(printf '%s\n' "$props" | grep -v '^ControlGroup=' \
        | tr '\n' ',')" "$current" "$events"
}

services=$(for unit in $SERVICES; do service_line "$unit"; done)
meminfo=$(grep -E '^(MemAvailable|MemTotal):' /proc/meminfo | tr -s ' ' | tr '\n' ',')
# shellcheck disable=SC2086 # the package names are words
versions=$(dpkg-query -W -f '${Package}=${Version},' $HELD 2>/dev/null || true)

line=$(SERVICES_TSV="$services" MEMINFO="$meminfo" VERSIONS="$versions" python3 -I -c '
import json, os, datetime
def pairs(text, sep="="):
    out = {}
    for part in filter(None, text.split(",")):
        key, _, value = part.partition(sep)
        out[key.strip()] = value.strip()
    return out
def number(value):
    value = (value or "").split()[0] if value else ""
    return int(value) if value.isdigit() else None
services = {}
for row in filter(None, os.environ["SERVICES_TSV"].split("\n")):
    unit, props, current, events = (row.split("\t") + ["", "", ""])[:4]
    p = pairs(props)
    services[unit] = {
        "active_state": p.get("ActiveState") or None,
        "n_restarts": number(p.get("NRestarts")),
        "invocation_id": p.get("InvocationID") or None,
        "memory_current": number(current),
        "memory_events": {k: number(v) for k, v in pairs(events, " ").items()},
    }
mem = {k: number(v) for k, v in pairs(os.environ["MEMINFO"], ":").items()}
print(json.dumps({
    "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    "services": services,
    "mem_available_kb": mem.get("MemAvailable"), "mem_total_kb": mem.get("MemTotal"),
    "held_versions": pairs(os.environ["VERSIONS"]),
}, sort_keys=True))
')

if [ "$CHECK" -eq 1 ]; then
    printf '%s\n' "$line"
    exit 0
fi
printf '%s\n' "$line" >> "$REPORTS/watch-$(date -u +%Y-%m-%d).jsonl"
