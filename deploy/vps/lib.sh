# shellcheck shell=bash
# lib.sh: helpers of the AXON server kit (Fase 4, crit 26). Sourced, never run.
#
# Every script: exit 2 when not root; `--check` changes nothing and exits 0; a run that
# finds everything in place prints `unchanged`. No helper prints a file's content, so no
# token or password reaches the terminal or a log.

CHECK=${CHECK:-0}
CHANGED=0
SELF=${SELF:-axon-kit}

need_root() {
    if [ "$(id -u)" -ne 0 ]; then
        echo "$SELF: run as root" >&2
        exit 2
    fi
}

note() { echo "$SELF: $*"; }

changed() {
    CHANGED=$((CHANGED + 1))
    note "$*"
}

# put_text <path> <mode> <owner:group> <text>: write when the content, mode or owner differ.
put_text() {
    local path=$1 mode=$2 owner=$3 text=$4
    local want_mode want_owner
    want_mode=$(printf '%o' "0$mode")
    want_owner=$owner
    if [ -f "$path" ] && [ "$(cat "$path")" = "$text" ] \
        && [ "$(stat -c '%a' "$path")" = "$want_mode" ] \
        && [ "$(stat -c '%U:%G' "$path")" = "$want_owner" ]; then
        return 0
    fi
    if [ "$CHECK" -eq 1 ]; then
        note "check: would write $path ($mode $owner)"
        CHANGED=$((CHANGED + 1))
        return 0
    fi
    install -d -m 0755 "$(dirname "$path")"
    local tmp
    tmp=$(mktemp "$(dirname "$path")/.axon-kit.XXXXXX")
    printf '%s\n' "$text" > "$tmp"
    chmod "$mode" "$tmp"
    chown "$owner" "$tmp"
    mv -f "$tmp" "$path"
    changed "wrote $path"
}

# put_file <source> <path> <mode> <owner:group>
put_file() {
    put_text "$2" "$3" "$4" "$(cat "$1")"
}

# ensure_dir <path> <mode> <owner:group>
ensure_dir() {
    local path=$1 mode=$2 owner=$3
    local want_mode
    want_mode=$(printf '%o' "0$mode")
    if [ -d "$path" ] && [ "$(stat -c '%a' "$path")" = "$want_mode" ] \
        && [ "$(stat -c '%U:%G' "$path")" = "$owner" ]; then
        return 0
    fi
    if [ "$CHECK" -eq 1 ]; then
        note "check: would make $path ($mode $owner)"
        CHANGED=$((CHANGED + 1))
        return 0
    fi
    install -d "$path"
    chown "$owner" "$path"
    chmod "$mode" "$path"
    changed "made $path ($mode $owner)"
}

finish() {
    if [ "$CHECK" -eq 1 ]; then
        note "check: $CHANGED change(s) would be made; nothing changed"
    elif [ "$CHANGED" -eq 0 ]; then
        echo "unchanged"
    else
        note "$CHANGED change(s)"
    fi
}
