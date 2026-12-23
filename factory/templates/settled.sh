# The recorded home: the kernel a plain reboot lands on and every trial returns to. Recorded by
# factory/promote in /var/lib/j414c-home/home.json. Without a record it is dock05, but only where
# the Dec 6 dock05 kit is still installed (the rehearsal's starting state; the laptop's was removed
# on Dec 15), else home_record fails. It sets HOME_NAME, HOME_REL, HOME_STAGE, HOME_STAGE_SHA,
# HOME_UKI, HOME_UKI_SHA, HOME_ACK (helper with boot_identity() and installed()) and HOME_VERIFY
# (command array that verifies the installed menu, hand-off, acknowledgement and marker).
# shellcheck disable=SC2034 # the HOME_* variables are for the scripts that source this file
home_record() {
    local r=${SETTLED_ROOT-} f=${SETTLED_ROOT-}/var/lib/j414c-home/home.json fields
    HOME_NAME=dock05 HOME_REL=7.3.0-j414c-dock05-5b79c388 HOME_STAGE=m1n1/j414c-dock05.bin
    HOME_STAGE_SHA=f90fe9c75d9db0399a8e42dbfd01394b9f7ec673b131485baadf4bc77dfeb511
    HOME_UKI=j414c-dock05.efi HOME_UKI_SHA=df90492699c9efd0559607b4105440480a9287d29859c0f446c1bdd2dcd7cc8b
    HOME_ACK=$r/usr/local/libexec/j414c-dock05-ack HOME_VERIFY=("$r/var/lib/j414c-default-dock05/deploy" verify)
    [[ -e $f ]] || { [[ -e $r/var/lib/j414c-default-dock05/deploy ]] && return 0; echo "no home is recorded ($f)" >&2; return 1; }
    mapfile -t fields < <(jq -r '.name, .release, .stage, .stage_sha256, .uki, .uki_sha256, .ack, (.verify | join(" "))' "$f") || return 1
    [[ ${#fields[@]} == 8 && ${fields[0]} =~ ^[a-z][a-z0-9]{5}$ && ${fields[2]} == "m1n1/j414c-${fields[0]}.bin" &&
        ${fields[3]} =~ ^[0-9a-f]{64}$ && ${fields[4]} == "j414c-${fields[0]}.efi" && ${fields[5]} =~ ^[0-9a-f]{64}$ ]] ||
        { echo "malformed home record $f" >&2; return 1; }
    HOME_NAME=${fields[0]} HOME_REL=${fields[1]} HOME_STAGE=${fields[2]} HOME_STAGE_SHA=${fields[3]}
    HOME_UKI=${fields[4]} HOME_UKI_SHA=${fields[5]} HOME_ACK=$r${fields[6]}
    read -ra HOME_VERIFY <<<"${fields[7]}"
    HOME_VERIFY[0]=$r${HOME_VERIFY[0]}
}

# settled_boot: may trials be installed, armed, cancelled or retired from this boot? Prints
# "home", or the name of the running trial, and returns 0 when the running kernel is either
#   - the recorded home, booted through its own Stage 2, or
#   - a trial of this harness whose test is over: /chosen/aurora,trial names its Stage 2, its
#     installed receipt names this kernel release, its kernel notes and UKI pin match, it returned
#     the marker to the home on this boot, its one-shot test was started, and neither its test
#     nor its alarm unit is still active (stay mode, a finished test, or one the operator stopped).
# Otherwise it explains why on stderr and returns 1. SETTLED_ROOT prefixes every path (rehearsal).
settled_boot() {
    local r=${SETTLED_ROOT-} rel dt t lib st u s
    home_record || return 1
    read -r rel <"$r/proc/sys/kernel/osrelease" || return 1
    dt=$(tr -d '\0' <"$r/proc/device-tree/chosen/aurora,trial" 2>/dev/null)
    if [[ $rel == "$HOME_REL" && $dt == "$HOME_STAGE" ]]; then echo home; return 0; fi
    [[ $dt =~ ^m1n1/j414c-([a-z][a-z0-9]{5})\.bin$ ]] || { echo "running kernel $rel is neither the home ($HOME_NAME) nor a trial of this harness (Stage 2 '$dt')" >&2; return 1; }
    t=${BASH_REMATCH[1]} lib=$r/usr/local/lib/j414c-${BASH_REMATCH[1]} st=$r/var/lib/j414c-${BASH_REMATCH[1]}
    [[ $(jq -r '.trial + " " + .kernel_release' "$lib/receipt.json" 2>/dev/null) == "$t $rel" ]] || { echo "kernel $rel is neither the home ($HOME_NAME) nor trial $t's installed kernel" >&2; return 1; }
    { cmp -s "$lib/kernel.notes" "$r/sys/kernel/notes" && cmp -s "$lib/uki.prop" "$r/proc/device-tree/chosen/aurora,j414c-uki-sha256"; } || { echo "trial $t's kernel notes or UKI pin do not match this boot" >&2; return 1; }
    [[ -s $st/returned && $(<"$st/returned") == "$(<"$r/proc/sys/kernel/random/boot_id")" ]] || { echo "trial $t did not return the marker to the home on this boot" >&2; return 1; }
    [[ -e $st/started && ! -e $st/run-once ]] || { echo "trial $t's test has not started yet" >&2; return 1; }
    for u in test alarm; do
        s=$(systemctl show -p ActiveState --value "j414c-$t-$u.service")
        [[ $s == inactive || $s == failed ]] || { echo "j414c-$t-$u.service is $s; let it finish or stop it first" >&2; return 1; }
    done
    echo "$t"
}
