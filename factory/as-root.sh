# shellcheck shell=bash
# as_root <why> <script>: run a script as root behind one polkit prompt. Sourced, not run.
#
# One command argument holds at most 128 KiB, which a queue of about ten trials exceeds, so the
# script goes over stdin. Its SHA-256 is in the command being approved, and root runs nothing else.
as_root() {
    local hash cmd
    hash=$(printf %s "$2" | sha256sum)
    # shellcheck disable=SC2016 # expanded by the root shell
    cmd=(/usr/bin/bash -c 's=$(/usr/bin/cat; echo .); s=${s%.}
[[ $(printf %s "$s" | /usr/bin/sha256sum) == "$1  -" ]] || { echo "The script is not the approved one; nothing was run" >&2; exit 1; }
eval "$s"' j414c-factory "${hash%% *}")
    omarchy-shell -q omarchy.polkit expect "${cmd[*]}" "$1"
    printf %s "$2" | pkexec "${cmd[@]}"
}
