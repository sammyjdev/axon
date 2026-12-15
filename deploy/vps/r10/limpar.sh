#!/usr/bin/env bash
# axon-r10-limpar (R10 usage test, chain 20261215-axon-r10-teste-uso, crit 12; G-R5, G-RX,
# G-R6). Installed by root as /usr/local/sbin/axon-r10-limpar and run with sudo.
#
# Empties the project openbot-jay: for the origins import-openbot (the seeds) and jay (what
# Jay wrote), exports the decisions as axon into a temporary folder, then forgets each id.
# The temporary folder is made and removed as axon, also on error. Prints only ids, sha8
# and counts. The project is the fixed string openbot-jay; no argument is read.
#
# Exit: 0 when `axonctl pilot r11 --project openbot-jay` then reports 0 decisions; 1 when a
# decision is left or a step fails. A second run on an empty project prints `exported 0`
# for both origins and exits 0.
set -euo pipefail

AXONCTL=${AXONCTL:-/opt/axon/bin/axonctl}
PROJECT=openbot-jay
AGENT=jay
ORIGINS="import-openbot jay"
SINCE=2026-01-01

if [ $# -ne 0 ]; then
    echo "axon-r10-limpar: takes no argument" >&2
    exit 1
fi

as_axon() {
    (cd / && runuser -u axon -- "$@")
}

tmp=""
finish() {
    rc=$?
    if [ -n "$tmp" ]; then
        as_axon rm -rf -- "$tmp" || rc=1
    fi
    if [ "$rc" -ne 0 ]; then
        exit 1
    fi
}
trap finish EXIT

tmp=$(as_axon mktemp -d)
case "$tmp" in
    /*) ;;
    *) echo "axon-r10-limpar: no temporary folder" >&2; tmp=""; exit 1 ;;
esac

for origin in $ORIGINS; do
    listed=$(as_axon "$AXONCTL" export openbot-memories --agent "$AGENT" --origin "$origin" \
        --since "$SINCE" --out "$tmp/fim-$origin.jsonl")
    exported=$(printf '%s\n' "$listed" | grep -E '^exported [0-9]+$' || true)
    if [ -z "$exported" ]; then
        echo "axon-r10-limpar: export of $origin gave no count" >&2
        exit 1
    fi
    echo "$origin: $exported"
    ids=$(printf '%s\n' "$listed" | awk '$1 ~ /^dec-[0-9][0-9][0-9]+$/ && $2 ~ /^[0-9a-f]{8}$/ {print $1 " " $2}')
    while read -r id sha; do
        [ -n "$id" ] || continue
        as_axon "$AXONCTL" forget --project "$PROJECT" --id "$id" >/dev/null
        echo "forgotten $id $sha"
    done <<< "$ids"
done

report=$(as_axon "$AXONCTL" pilot r11 --project "$PROJECT")
left=$(printf '%s' "$report" | python3 -I -c \
    'import json, sys; print(int(json.load(sys.stdin)["decisions"]))')
echo "decisions: $left"
if [ "$left" -ne 0 ]; then
    exit 1
fi
