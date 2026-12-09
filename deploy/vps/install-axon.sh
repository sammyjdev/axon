#!/usr/bin/env bash
# install-axon.sh --stage prepare|activate [--validity-labels on|off] [--check]
#
# Fase 4 (crit 26-27): the AXON install, in two stages.
# - prepare (G-2b): the venv from requirements.lock (--require-hashes), axonctl, /etc/axon,
#   the folders and the units. It enables and starts nothing, and migrates nothing.
# - activate (G-4): only when /var/lib/axon/.rehearsal-pass holds the commit of
#   /opt/axon/src (the rehearsal passed on this very code). It migrates `axon` as
#   axon-migrate, then enables and starts axon-mcp, axon-dump.timer and axon-watch.timer.
#   It never creates or changes the credential: G-4 makes it once.
#
# Exit: 0 done, `unchanged` or --check; 1 a step failed; 2 not root; 3 activate refused.
set -euo pipefail

SELF=install-axon
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=lib.sh
. "$HERE/lib.sh"

STAGE=""
LABELS=off
while [ $# -gt 0 ]; do
    case "$1" in
        --stage) STAGE=${2:-}; shift 2 ;;
        --validity-labels) LABELS=${2:-}; shift 2 ;;
        --check) CHECK=1; shift ;;
        *) echo "$SELF: unknown argument $1" >&2; exit 1 ;;
    esac
done
case "$STAGE" in prepare|activate) ;; *) echo "$SELF: --stage prepare|activate" >&2; exit 1 ;; esac
case "$LABELS" in on|off) ;; *) echo "$SELF: --validity-labels on|off" >&2; exit 1 ;; esac
need_root

SRC=${AXON_SRC:-/opt/axon/src}
OPT=${AXON_OPT:-/opt/axon}
VENV=$OPT/venv
PYTHON=${AXON_PYTHON:-python3.12}
MARKER=${AXON_REHEARSAL_MARKER:-/var/lib/axon/.rehearsal-pass}
CREDENTIAL=/etc/credstore.encrypted/axon-mcp-token
UNITS="axon-mcp.service axon-dump.service axon-dump.timer axon-watch.service axon-watch.timer"
STARTED="axon-mcp.service axon-dump.timer axon-watch.timer"

prepare() {
    if ! getent passwd axon >/dev/null || ! getent passwd axon-migrate >/dev/null; then
        echo "$SELF: run users-roles.sh first (no axon or axon-migrate user)" >&2
        exit 1
    fi
    if ! getent group openbot >/dev/null; then
        echo "$SELF: no openbot group (the trace and reports are shared with it)" >&2
        exit 1
    fi

    # the venv: hashed dependencies, then the package itself with no other download
    local stamp want
    want="$(sha256sum "$HERE/requirements.lock" | cut -c1-64) $(git -C "$SRC" rev-parse HEAD)"
    stamp=$(cat "$VENV/.axon-installed" 2>/dev/null || true)
    if [ "$stamp" != "$want" ]; then
        if [ "$CHECK" -eq 1 ]; then
            note "check: would build $VENV from requirements.lock (--require-hashes)"
            CHANGED=$((CHANGED + 1))
        else
            install -d -m 0755 "$OPT"
            [ -x "$VENV/bin/python" ] || "$PYTHON" -m venv "$VENV"
            "$VENV/bin/pip" install --quiet --disable-pip-version-check --no-input \
                --require-hashes -r "$HERE/requirements.lock"
            "$VENV/bin/pip" install --quiet --disable-pip-version-check --no-input \
                --no-deps --no-build-isolation "$SRC"
            echo "$want" > "$VENV/.axon-installed"
            changed "built $VENV"
        fi
    fi

    ensure_dir "$OPT/bin" 0755 root:root
    put_file "$HERE/axonctl" "$OPT/bin/axonctl" 0755 root:root

    ensure_dir /etc/axon 0755 root:root
    put_file "$HERE/etc/axon.env" /etc/axon/axon.env 0644 root:root
    local declared toml
    declared=$(grep -o '^declared_at = "[^"]*"' /etc/axon/identity.toml 2>/dev/null \
        | cut -d'"' -f2 || true)
    [ -n "$declared" ] || declared=$(date -u +%Y-%m-%dT%H:%M:%SZ)
    put_text /etc/axon/identity.toml 0644 root:root \
        "$(sed "s/__DECLARED_AT__/$declared/" "$HERE/etc/identity.toml")"
    if [ "$LABELS" = on ]; then toml=true; else toml=false; fi
    put_text /etc/axon/axon.toml 0644 root:root \
        "$(sed "s/__VALIDITY_LABELS__/$toml/" "$HERE/etc/axon.toml")"

    ensure_dir /var/lib/axon 0751 axon:axon
    ensure_dir /var/lib/axon/data 0751 axon:axon
    ensure_dir /var/lib/axon/data/trace 2750 axon:openbot
    ensure_dir /var/lib/axon/reports 2750 axon:openbot
    ensure_dir /var/lib/axon/import 0700 axon:axon
    ensure_dir /var/backups/axon 0750 axon:axon

    local before=$CHANGED unit
    for unit in $UNITS; do
        put_file "$HERE/units/$unit" "/etc/systemd/system/$unit" 0644 root:root
    done
    if [ "$CHANGED" -gt "$before" ] && [ "$CHECK" -eq 0 ]; then
        systemctl daemon-reload
    fi
}

activate() {
    local head
    head=$(git -C "$SRC" rev-parse HEAD)
    if [ ! -f "$MARKER" ] || [ "$(cat "$MARKER")" != "$head" ]; then
        echo "$SELF: activate_refused: no REHEARSAL PASS for ${head:0:8} in $MARKER" >&2
        exit 3
    fi
    if [ ! -e "$CREDENTIAL" ]; then
        echo "$SELF: activate_refused: no credential at $CREDENTIAL (G-4 makes it once)" >&2
        exit 3
    fi
    if ! runuser -u axon-migrate -- "$OPT/bin/axonctl" db status >/dev/null 2>&1; then
        if [ "$CHECK" -eq 1 ]; then
            note "check: would migrate axon as axon-migrate"
            CHANGED=$((CHANGED + 1))
        else
            runuser -u axon-migrate -- "$OPT/bin/axonctl" db migrate
            runuser -u axon-migrate -- "$OPT/bin/axonctl" db status
            changed "migrated axon as axon-migrate"
        fi
    fi
    local unit
    for unit in $STARTED; do
        if [ "$(systemctl is-enabled "$unit" 2>/dev/null || true)" = enabled ] \
            && systemctl is-active --quiet "$unit"; then
            continue
        fi
        if [ "$CHECK" -eq 1 ]; then
            note "check: would enable and start $unit"
            CHANGED=$((CHANGED + 1))
        else
            systemctl enable --now --quiet "$unit"
            changed "enabled and started $unit"
        fi
    done
}

"$STAGE"
finish
