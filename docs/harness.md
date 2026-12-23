# Harness reference

Working notes for the scripts in `factory/`, written for the one Mac they run on (called `m2pm` here). Start with the
[README](../README.md). Files under `factory/seed`, `factory/conf.d`, `trials`, `research` and `upstream`, and paths outside
this folder, are not published.

Each trial boots once, runs one test, and leaves. Several trials can be chained in one queue: you start the queue from the docked dock05 desktop, reboot once, and each trial boot arms the next one and reboots straight into it. After the last trial the machine comes back to dock05. Trials are named with exactly six characters (`^[a-z][a-z0-9]{5}$`), for example `pmbase`, `pmaes1` and `pmatc1`.

"dock05" below means **the home**: the kernel a plain reboot lands on and every trial returns to. The laptop started with the dock05 build of Dec 6 as its home; since Dec 15 dock05 is no longer installed and the home is whatever `factory/promote` recorded last (see [The home](#the-home)). Every guard reads the recorded home from `/var/lib/j414c-home/home.json`. A new kernel trial needs `trials/<t>/cmdline` copied from the home's trial: the reference command line still unlocks the LUKS root that was removed on Dec 14.

`factory/seed/` holds the inputs every build derives from: the dock05 config, device tree, `appledrm.ko`, Stage 2 and UKI with its command line and initrd (`seed/ref`), and the dock04 U-Boot inputs (`seed/loader-dock04`).

## The sequence

```sh
cd ~/Downloads/aurora-j414c/m2pm
./build pmaes1 && factory/prepare pmaes1        # per trial, unprivileged (done for you)
factory/queue pmaes1 pmatc1 pmflr2              # 1 polkit prompt: install all three, arm the first
#                                                 reboot once
#                                                 four boots: pmaes1, pmatc1, pmflr2, then dock05
factory/report                                  # back on dock05: every trial of the queue
factory/cleanup                                 # 1 polkit prompt: remove every finished trial
```

For a queue of N trials, that is:

- **2 polkit prompts**: `queue` and `cleanup`.
- **1 reboot** that you trigger.
- **No disk unlocks**, since the root has not been encrypted since Dec 14.

Each trial boot reboots itself as soon as its logs are saved: about 3 s after its test ends, not after a fixed wait. Between the last trial and dock05, the dock05 hand-off makes one more automatic restart; it does not need you.

A single trial is just a queue of one: `factory/queue pmaes1`. `trials/<t>/authorize` and `trials/<t>/authorize retire` still work for one trial at a time.

### Cancel before rebooting

Run this on the same dock05 boot:

```sh
factory/queue --cancel    # 1 polkit prompt: armed -> ready for dock05, then removes every trial of the queue
```

It refuses after the reboot, and it refuses if the marker is not armed for the queue's first trial.
It reads the queue from the installed trials (the pending one, then each `next`), so it also
cancels a queue whose root script was printed with `--print` and run by hand.

### From a trial boot (stay mode or a stopped test)

You do not need to go back to dock05 to queue the next trial. `factory/queue`, `--cancel`, `--print` and `factory/cleanup` also run on a trial kernel of this harness once its test is over. Concretely: that trial returned the marker on this boot, its test started, and its test and alarm units are inactive (stay mode, or stopped by hand). `templates/settled.sh` holds the check. All other guards are unchanged: the marker must be ready for dock05, pins, ESP room, the installed dock05 files.

- **Skipped on a trial boot:** the dock05 boot-identity check, which only exists on dock05.
- **Never touched:** the running trial's own files.
- **Cleanup:** skips the running trial with a line saying so.
- **One prompt for both:** `factory/queue --cleanup <t...>` retires the finished trials and installs the queue together.
- **Interrupted trials:** a test that started without saving a final status is incomplete. `factory/report` distinguishes a still-running test from an interruption, but cannot tell from those files alone whether an operator stopped it. `cleanup` retires and archives it from any later boot.

The test limit and the alarm backstop count `CLOCK_MONOTONIC` time (`factory/monotimer.c`), so a trial that suspends is not charged for the time asleep. `status` has `elapsed_s` (awake) and `wall_s`.

### Rules

- **Prepare order for device-tree-only trials.** A device-tree-only trial (its `trials/<t>/kernel` names another trial, as `pmaes1` names `pmbase`) needs that kernel trial prepared first. The kernel trial does not need to be deployed or queued.
- **Test limit.** Optional `trials/<t>/limit` holds the test limit in seconds (default 40, maximum 300). The alarm backstop reboots 20 s after the limit. Run `factory/prepare` again after changing it.
- **Variants: no rebuild.** A trial whose `trials/<t>/base` names a prepared kernel trial and whose `commit` is that trial's own commit is a variant of it: `build` compiles nothing and `prepare` adopts the base's UKI and device tree byte for byte under the new name, in seconds. Use it for anything around the kernel: another `loader`, `stay`, `test` or `limit`, or a second run. A trial that has been armed is never armed again, so a change of mind about `stay` is a new variant, not a new kernel.
- **Again: a used trial's kernel once more.** A trial boots once. `factory/again <t> <new> [stay|nostay]` makes `<new>` a variant of `<t>` (same commit, command line, loader, test and limit, on the kernel `<t>` used), builds nothing and prepares it in seconds; then `factory/queue <new>`. `factory/promote` accepts a variant from its own settled boot, so a kernel can be tried again and made the home without a rebuild. A home promoted from a variant keeps its module tree under the base trial's release: `factory/remove-kernel <base>` refuses while it is the home's.
- **U-Boot trials.** `factory/loader/register-uboot <name> <u-boot checkout> <note>` builds a committed U-Boot twice from clean, requires identical bytes and records it in `uboots/<name>`. A trial boots it only when `trials/<t>/uboot` names it, and `factory/queue` prints `U-BOOT TRIAL` before the prompt. The source is built unchanged; only the configuration differs from `apple_m1_defconfig`. Two settings matter. The guarded boot sequence runs from `preboot`, because U-Boot `main` replaces a default `bootcmd` with its own boot of the installed system, which would silently skip the trial. Quiet boot is off, because otherwise U-Boot keeps Aura's logo up and its menu runs unseen. U-Boot reports to Linux by overwriting two `/chosen` properties that Stage 2 creates: `aurora,kbd-dev` and `aurora,kbd-test`.
- **Loader trials.** `factory/loader/register <name> <aura checkout> <note>` builds an Aura twice from clean, requires identical bytes and records it in `loaders/<name>`. A trial boots it only when `trials/<t>/loader` names it; `factory/queue` prints `LOADER TRIAL` before the prompt and refuses any other Aura that is not the qualified one. Change the loader or the kernel in one boot, never both: keep the other at something already booted.
- **Command line.** A kernel trial's UKI gets the reference command line (`pr4888-912462bb/uki/image.AtAvHe/cmdline`) unless the optional `trials/<t>/cmdline` exists (one line, same format). Then `assemble-uki` embeds that file, and `qualify.py` refuses it unless it differs from the reference only in `rd.luks.*` arguments: every other argument identical and in the same order. The same rule applies to its comparison with `/proc/cmdline`. `compose` and `verify-pair` pin that section's digest instead of the reference's, and device-tree-only trials inherit the file of their kernel trial. `pmtol1` (adds `rd.luks.options=…=nofail`) and `pmpln1` (no `rd.luks.*`) use it; see `research/decrypt/plain-boot.md`.
- **Describe it.** `trials/<t>/about` holds `name=`, `learn=`, `screen=` and, only if someone has to act, `you=`. `factory/queue` prints them after arming, with how far each boot gets (from `limit` and `stay`); `factory/plan [t...]` prints them again. `factory/again` copies the file. A missing one is reported, not refused.
- **When `factory/queue` refuses.** It installs nothing when:
  - a trial is listed twice or is not prepared;
  - the running kernel is neither the home nor a finished trial;
  - the marker is not exactly ready for dock05;
  - another trial is pending;
  - the ESP lacks room for the first Stage 2 plus the 30 MiB and 8 KiB reserve;
  - `/boot` lacks room for every queued UKI.
  
  Each trial's `deploy` then repeats the dock05 acknowledgement and `deploy verify` checks, and refuses if any of its target files already exists. The ESP has about 36 MB free and a Stage 2 is about 4.5 MB. That is why only the trial about to boot has its Stage 2 on the ESP; the later ones wait root-only in their state directories.
- **Preparing a trial again.** Run `rm -rf trials/<t>/bundle trials/<t>/prep`, and do the same for every device-tree-only trial built on it. Then run `factory/prepare <t>`. If the trial is installed, run `factory/cleanup` first: cleanup skips a trial whose installed receipt no longer matches its bundle.

## Measuring power

`factory/power NAME --off CMD --on CMD` compares power draw with a change off and on, in one session, for
`--workloads idle,video,scroll`. Each round measures off, on, on, off so a steady drift cancels, and the
result carries a 95% margin. Without `--off`/`--on` nothing changes and it reports its own noise: do that
first, because no saving smaller than that noise can be shown.

`factory/power-prove` does that check in one go, about an hour: a no-change run, then the keyboard light as a
change known to be real. The default is 8 rounds (40 minutes per workload); in simulation 4 rounds usually
missed a real 0.2 W saving.

Run it from a plain terminal, unplugged and undocked, with agents and VMs closed; it refuses otherwise. It
sets the brightness, turns the keyboard light off and holds off the screensaver and lock, then puts them
back. Results go to `power-results/`, one line per workload in `results.tsv`.

`factory/power-night record DIR [HOURS]` needs none of those conditions: it logs power while the Mac is in
use, and `factory/power-night report DIR` says how small a change could be found in that noise by switching it
on and off at random. For a driver that should put a device to sleep, first check the device itself
(`power_state` and `power/runtime_suspended_time` in its `/sys/bus/pci/devices/` folder); other programs do
not disturb that.

## Hardware rows for other people's PRs

`rows/test` is one test shared by every power PR trial: each trial is plain `main` plus one unchanged PR head, and
passes only if that PR's own effect is seen. `rwmain` (plain `main`) and `rwslp1` (its suspend variant) run the same
probes for the before column. `sudo rows/test --rehearse` runs them on the current kernel without a restart; expect
every probe to complete, not to show an effect. Results are in each trial's `results/facts.json`.

The suspend trials go last: the test limit does not count time asleep, so a Mac that never wakes ends the queue.

## What gets installed

| Path | What it is |
| --- | --- |
| `/boot/efi/m1n1/j414c-<t>.bin` | The trial Stage 2: aura, the trial device tree, and U-Boot looking for `/j414c-<t>.efi`. Only while the trial is armed: the first trial's is placed by `queue`, each later one by the chain step. The return service deletes it. |
| `/var/lib/j414c-<t>/stage2.bin` | A later queued trial's Stage 2, root-only, until the chain step places it. |
| `/boot/j414c-<t>.efi` | The UKI. A device-tree-only trial gets the same bytes as its kernel trial's UKI, under its own name. |
| `/usr/lib/modules/<release>` | The module tree, shared by trials with the same release. `deploy` installs it only if it is missing. If it exists, it must hash to the qualified tree and is never overwritten. |
| `/etc/systemd/system/linux-modules-cleanup.service.d/50-j414c-trials.conf` | Keeps queued trials' module trees (see below). Installed by `deploy`; removed by `retire`/`cleanup` once no installed trial is left to run. |
| `/usr/local/lib/j414c-<t>` | The helpers, the test, `receipt.json`, the identity files, and `mcc-dump`, `slc-chase` and `pstate-watch`. |
| `/var/lib/j414c-<t>` | State and results. Group `muness`, readable without sudo. Holds `queue` (queue id and position), `next` (the next trial) and `bundle.sha256` (the manifest the chain step checks the helpers against). |
| `j414c-<t>-{return,test,alarm}.service` | Installed in `/etc/systemd/system` and enabled. |
| `queues/<date>-<id>/` | Unprivileged, in this directory: order, id, manifest pins. `queues/latest` points at the last installed queue. |

## What happens at boot

1. **aura spends the marker.** `/aura-try` holds `armed\nm1n1/j414c-<t>.bin\n`. aura rewrites `armed` to `spent` on disk, reads it back, and only then loads the trial Stage 2 (`tested/aura/rust/src/trial.rs`, `rust/src/chainload.rs` `take_trial`). The trial's aura stages run under the trial watchdog (`src/wdt.c` `wdt_arm_trial`).
2. **U-Boot checks the trial.** It checks the board, `aurora,trial`, firmware 13.5, policy, sleep mailbox, ESP and boot partition GUIDs, and UKI size. It then loads `/j414c-<t>.efi` and checks it against the SHA-256 that the Stage 2 appended. If any check fails, it resets (`factory/loader/check-build`: the dock04 bootcmd with only the three filenames changed).
3. **The real root starts.** There:
   - `j414c-<t>-return.service` restores `ready\nm1n1/j414c-dock05.bin\n` and deletes the trial Stage 2, *before the test runs*. From here on, any reset or reboot lands on dock05.
   - `j414c-<t>-alarm.service` and `j414c-<t>-test.service` start only if `run --check` accepts the boot: this trial's kernel release *and* this trial's Stage 2 in `/proc/device-tree/chosen/aurora,trial`. A sibling trial with the same release (pmbase/pmaes1) is skipped without consuming anything.
   - The alarm consumes its one-shot `alarm-once` file and waits limit + 20 s.
   - The test wrapper consumes `run-once`, then checks identity: the Stage 2 name, the three Stage 2 measurements, the UKI pin, the kernel notes, the appledrm build ID and the runtime module files. It takes a snapshot, runs the test with the hard limit, takes a second snapshot, and saves `dmesg`, `journalctl -b -k`, the filtered errors and the status (breadcrumb `logs-saved`).
4. **Chain step.** If the trial has a `next`, the wrapper runs the next trial's `marker chain <this trial>`. This happens only after `logs-saved`, and only if this trial's identity was ok; a failed test does not stop the queue. The step checks:
   - **Same boot:** this is the previous trial's boot (release, `/chosen/aurora,trial`, `returned` equals this boot ID), and the previous trial's identity was ok.
   - **Queue links:** the previous trial's `next` names this trial, in the same queue id.
   - **Unused trial:** this trial was never armed, run, cancelled or abandoned (`run-once` and `alarm-once` both present). No trial is pending, and the marker is exactly ready for dock05.
   - **Fixed boot files:** the mounts' PARTUUIDs, and the digests of `boot.bin`, `j414c-dock05.bin` and `/boot/j414c-dock05.efi` (the same pins as `arm`).
   - **This trial's files:** the staged Stage 2 digest against the receipt, the UKI digest against the receipt, every installed helper against `bundle.sha256`, the runtime module files against `runtime.sha256`, and ESP room for the Stage 2 plus the reserve.

   Then it renames the previous trial's `next` to `next-taken`, so the step can never repeat. It places the Stage 2 on the ESP (temporary file, fsync, rename, digest re-check), writes `pending`, and only then rewrites ready to armed.

   **Not re-checked at the chain step**, because those tools are dock05-only and were run once by `factory/queue` on dock05 for every trial: `j414c-dock05-ack` (EFI variables, command line, dock05 module tree, limine menu, acknowledgement timer) and `/var/lib/j414c-default-dock05/deploy verify` (menu, hand-off EFI, package ownership). The full module tree hash is not repeated either; `deploy` verified it.
5. **Reboot.** With no next trial armed, the wrapper first arms the home itself (`marker home`: ready -> armed for the home, after the same check of the home's Stage 2 the hand-off makes; breadcrumb `home-armed`, or `home-not-armed` where that is refused). Then it requests the reboot right away. If the shutdown hangs for 30 s, it forces the reboot. If the test or wrapper hangs instead, the alarm requests the reboot at limit + 20 s and forces it 30 s later, with the marker left ready.
6. **The next boot.** If the marker is armed, for the next trial or for the home, aura boots that directly (step 1): a finished trial is followed by the home with no pass through the boot menu. Where the marker reads ready (a stay-mode trial restarted later, the alarm's reboot, a plain restart of the home), aura boots the configured image, and the home's hand-off arms the home once and restarts into it (`dock05-default/efi/handoff.c`).

### Why a queue ends and never loops

- **Each trial is armed at most once.** A chain step is accepted only on the previous trial's own boot. It consumes the previous trial's `next` pointer, and it needs the next trial unused. `factory/queue` refuses duplicate names. So N trials take at most N trial boots.
- **Every interruption lands on dock05.** Nothing is armed before `logs-saved`. A reset, hang or kill before that leaves the marker ready for dock05, so the queue stops there.
- **A failed identity check stops the queue.**
- **An interrupted chain step can leave a `pending` with the marker still ready.** `factory/cleanup` clears it (`marker abandon`, on dock05 only, with the marker exactly ready).
- **A stopped queue leaves its unrun trials installed** (`run-once`, `stage2.bin`). `factory/cleanup` removes them, and they can be queued again.

## Module trees and kernel-modules-hook

Arch's `linux-modules-cleanup.service` (package kernel-modules-hook) runs on every boot. It moves every `/usr/lib/modules` tree that is neither the running release nor package-owned to `/usr/lib/modules/.old/` and deletes it; tmpfiles purges `.old` after 4 weeks. A queued trial's tree is neither on the boots before its own, so on the first hardware queue that service removed pmaes1's tree on pmflr3's boot, and the chain step refused.

The fix is a drop-in, `50-j414c-trials.conf`, with `ConditionPathExistsGlob=!/var/lib/j414c-*/run-once`:

- **While a trial is waiting to run:** as long as any installed trial still has its one-shot `run-once` file, the service is skipped on every boot. That covers trial boots, a dock05 boot in between, and the RC fallback boot.
- **Once every trial has run:** the condition is false, so the service runs normally again on the next boot, even if you never run `cleanup`. `retire`/`cleanup` then remove the drop-in.

`cleanup` also deletes the `.old` copies of our trial releases (only releases named in `trials/*/release`). A trial whose tree was cleaned away after it ran is simply reinstalled from its `modules.tar` the next time it is queued.

## If a trial kernel never reaches userspace

The marker was already spent before the trial loaded. So on the next start (a reset by the U-Boot guard or the trial watchdog, or holding the power button), aura ignores the spent marker and boots the configured stock Stage 2. The Omarchy menu's default entry, the home's hand-off, then finds `spent\nm1n1/j414c-<t>.bin\n`.

**The home follows, with no step by hand.** A trial's spent marker (six-character name, not the home's) is permission to arm the home, as `ready` is (`factory/home/handoff-trial-return.patch`, the `trial_spent()` check). The hand-off verifies the home's Stage 2, arms it and restarts once. On that home boot the trial's `j414c-<t>-return.service` records the return (breadcrumb `returned-to-home ... from=handoff`) and deletes the trial Stage 2; it leaves the marker to the home's acknowledgement, which makes it ready once the desktop is up. No test, alarm or chain step runs, so a queue stops there. Then run `factory/report` (the missing breadcrumbs show where the queue stopped) and `factory/cleanup`.

The RC is still what follows when the home itself is the problem:

- The home's Stage 2 fails its check in the hand-off, or the home's own marker is spent (a home boot that was not acknowledged): the hand-off prints "unacknowledged attempt" and starts the **pinned RC fallback** (`7.3.0-7-1-ARCH`) without restarting, with `factory/home/rc-cmdline`. If a trial's marker was still there, its return service on the RC restores ready for the home and deletes the trial Stage 2; reboot to return to the home.
- A home installed before this change (hand-off without `trial_spent`; dock05's) starts the RC after every failed trial. `factory/home/update-handoff` rebuilds, tests and reinstalls the recorded home's hand-off.

If the RC itself does not boot, the menu still has the independent RAM recovery entry.

## Where results land

`/var/lib/j414c-<t>/` contains:

| File | Contents |
| --- | --- |
| `breadcrumbs` | One fsynced line per stage: `armed-by=<prev>`, `returned-to-home home=<name>`, `alarm-armed`, `booted`, `identity-ok`, `test-start`, `test-exit=N`, `logs-saved`, `chained-next=<t>` / `chain-armed=<t>` (or `chain-FAILED=<t>`), `home-armed home=<name>` (or `home-not-armed`), `reboot-requested` |
| `status` | `result`, `exit`, `identity`, `timed_out`, `trial`, `kernel_release`, `boot_id`, `error_lines`, `limit_s`, `elapsed_s`, `next`, `chain` |
| `run.log` | Wrapper and test output |
| `kernel.dmesg` | Raw `dmesg -x` |
| `kernel.journal` | Raw `journalctl -b -k` |
| `kernel.errors` | Filtered errors: err-level lines and splat, oops, panic, stall and hung-task markers. The count is informational and does not decide pass or fail. |
| `results/` | The test's own files, plus `before/` and `after/` snapshots: genpd, always-on, runtime PM, state_synced, DRAM/fabric p-states, PMP floor, thermal, fans, crypto, Type-C, connectors |

- `factory/report` prints one row per trial in the latest queue, then details from attempts matching that queue and position. An unrelated pass for the same trial name is not evidence; missing attempt records are reported as unknown, not as a skip.
- `factory/report <t>` prints one trial from its installed state or most recent archive. Both report modes return success only for passing results.
- `factory/cleanup` (and `retire`) copy each trial that ran to `trials/<t>/results/<boot id>/` before removing it; `report` reads those copies too.

## Factory layout

| File | Role |
| --- | --- |
| `factory/queue`, `factory/cleanup`, `factory/report` | The operator commands above |
| `factory/prepare` | Orchestrates the steps below |
| `factory/assemble-uki`, `factory/retain-initrd.py` | Kernel trials only. Fresh mkinitcpio module records spliced into the retained dock04 unlock userspace. |
| `factory/qualify.py` | Kernel trials only. Config seed, module signatures and dependencies, initrd contents, UKI layout, camera module in QEMU. |
| `factory/qualify-dtb.py` | Checks /chosen, the sleep controller and DCP display power against dock05. For device-tree-only trials, also lists every change against the base. |
| `factory/loader/{check-build,compose,verify-pair,admit-camera}` | Filename-only U-Boot, composed Stage 2 with receipt, independent re-verification |
| `factory/package.py` | Builds the bundle and generates `trials/<t>/{deploy,authorize,retire}` |
| `factory/render.py`, `factory/templates/` | Marker helper (arm, restore, cancel, abandon, chain), test wrapper, alarm and the three units |
| `factory/snapshot`, `factory/pstate-watch.c` | Power-state recorder; DRAM/fabric p-state sampler |
| `factory/rehearse`, `factory/check-marker.py` | Fake-root rehearsal including a three-trial queue (`factory/rehearse t1 t2 t3`), promotion, replacement of a home and removal of the replaced one (`factory/rehearse --promote <home> <t>`), and the marker and chain state-machine check (`factory/check-marker.py t1 t2 t3`). The fake root starts as the laptop was on Dec 6, with the dock05 kit as home. |
| `factory/promote`, `factory/home/`, `templates/{promote.sh,home-verify}` | Making a trial the home; hand-off, menu, acknowledgement and retention builders, the hand-off TCG test; `factory/home/update-handoff` reinstalls the recorded home's hand-off after a change to its source |
| `factory/remove-kernel`, `templates/remove-kernel.sh` | Removing an installed kernel that nothing boots any more (a replaced home) |

## The home

```sh
factory/promote <t> [--cleanup] [--queue <t2> ...]   # 1 polkit prompt, on <t>'s own settled boot
factory/remove-kernel <old home>                     # 1 polkit prompt, from the home
```

`factory/promote <t>` makes the running trial kernel the home in place of the recorded one. It runs only on that trial's own settled boot (stay mode or a stopped test), with the marker ready for the recorded home, that home verified and every pin matching. It builds `trials/<t>/home/` once (unprivileged): a hand-off EFI that is dock05's `handoff.c` with only the marker strings, the Stage 2 path/size/hash and the message changed (TCG-tested by `factory/home/test-handoff`), the pinned Limine menu with only its default and retry entries changed, dock05's acknowledgement with only its pins changed, and a retention package that owns the home's module directory. The root script then installs the retention package, the Stage 2 and the hand-off, stops `<t>` being a trial (units removed, state copied to `trials/<t>/results/<boot id>/`), and only then switches the acknowledgement, the menu, the marker and the home record, and runs `/var/lib/j414c-home/verify`. The replaced home's Stage 2, UKI, hand-off, modules and retention package stay installed, but nothing boots them any more: `factory/remove-kernel <old home>` removes them, after checking that the menu, the marker, the selector, every EFI the menu starts and the home acknowledgement no longer name it, and verifies the home before and after. `--cleanup` and `--queue` append the cleanup and queue steps to the same prompt; a failed retirement stops before anything is queued.

A plain reboot then boots the home through its own hand-off (one automatic restart). The home's acknowledgement marks the marker ready only after it has seen the home's measured identity and a healthy desktop, so a boot that is restarted from the greeter without signing in is not acknowledged.

**If the home does not come up:**
- The home's kernel never reaches the desktop: the marker stays spent, so the next start goes to the **pinned RC fallback** (`7.3.0-7-1-ARCH`). From there, pick "Retry home <t> once" in the Limine menu (8 s timeout).
- The hand-off itself fails its hash check in Limine, or its Stage 2 check: Limine stops with a hash error, or the hand-off prints "failed to verify" and boots the RC. In the Limine menu, pick the pinned RC entry.
- There is no way back to an earlier home: the RC is the only fallback (`factory/home/rc-cmdline`: plain Btrfs root, no LUKS volume to wait for; drilled with `factory/home/drill-fallback`).
