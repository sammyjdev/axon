#!/usr/bin/env bash
# rollback.sh [--check] (Fase 4, crit 30; G-12)
#
# Stops and disables axon-mcp.service, axon-dump.timer and axon-watch.timer. Nothing else:
# no database is dropped, no dump deleted, no user, role, credential or package removed, no
# hold changed, and Postgres is not touched.
#
# Exit: 0 done, `unchanged` or --check; 2 not root.
set -euo pipefail

SELF=rollback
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

UNITS="axon-mcp.service axon-dump.timer axon-watch.timer"
for unit in $UNITS; do
    enabled=$(systemctl is-enabled "$unit" 2>/dev/null || true)
    active=$(systemctl is-active "$unit" 2>/dev/null || true)
    if [ "$CHECK" -eq 1 ]; then
        note "check: $unit (${enabled:-unknown}, ${active:-unknown}) would be stopped and disabled"
        continue
    fi
    if [ "$enabled" != enabled ] && [ "$active" != active ] && [ "$active" != activating ]; then
        continue
    fi
    systemctl disable --now --quiet "$unit"
    changed "stopped and disabled $unit"
done
finish
