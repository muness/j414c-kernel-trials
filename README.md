# J414c kernel trials

How I test other people's [Aurora Linux](https://github.com/aurora-silicon/linux) kernel changes on one Mac: a 14-inch
MacBook Pro with an M2 Max (J414c, T6021). Each change gets its own boot. A whole batch runs from one restart, then the
Mac returns to its normal kernel.

- [Results](results/README.md): what each boot measured, including the runs that failed or proved nothing
- [rows/test](rows/test): the checks themselves
- [rows/kbd-test](rows/kbd-test): the keyboard and trackpad check for U-Boot changes. It needs someone at the Mac
- [Harness reference](docs/harness.md): how the boot chain works, and what happens when a boot fails

> [!WARNING]
> This installs kernels and changes what the Mac boots next. It is written for one machine: the partition IDs, the
> known-good kernel and the boot files are fixed in the scripts. Read it, borrow from it, but don't run `factory/` on
> another Mac.

## The method

1. **One change at a time.** Every trial kernel is the same `main` commit plus one unchanged PR head, with the same config
   and command line.
2. **Plain `main` runs the same checks.** That is the "before" column.
3. **Check the claim itself.** If a PR says a device now sleeps, the check reads whether the device slept.
4. **Rehearse first.** All checks run once on the current kernel, without a restart. A check that can't run is fixed
   before any boot is spent on it.
5. **"Inconclusive" is a result.** If the conditions weren't right, such as a Wi-Fi network that was too busy, the check
   says so and does not blame the change.
6. **Say what wasn't tested.** Each result posted on a PR lists the gaps. So far none of them measures power.

## What each check does

| Check | PR | Passes when |
|---|---|---|
| `sd` | [#7700](https://github.com/aurora-silicon/linux/pull/7700) | The empty card reader and its port sleep, and it survives 10 forced wakes |
| `bt_off` | [#7648](https://github.com/aurora-silicon/linux/pull/7648) | The Bluetooth function sleeps 10 of 10 times when switched off, then finds devices again |
| `bt_sleep` | [#7347](https://github.com/aurora-silicon/linux/pull/7347) | The Bluetooth function sleeps during suspend, switched off and on |
| `wifi_nap` | [#7652](https://github.com/aurora-silicon/linux/pull/7652) | The firmware is given a 10 ms sleep return under light traffic |
| `wifi_idle` | [#7352](https://github.com/aurora-silicon/linux/pull/7352) | An idle link stops resending the same firmware settings |
| `psimon` | [#7639](https://github.com/aurora-silicon/linux/pull/7639) | A pressure monitor started from a performance core runs on the efficiency cores |
| `irq` | [#7638](https://github.com/aurora-silicon/linux/pull/7638) | An interrupt's handler thread follows the requested CPU mask |
| `eas` | [#7640](https://github.com/aurora-silicon/linux/pull/7640) | A nearly idle task wakes on an efficiency core at least 45 of 60 times |
| `video` | [#7392](https://github.com/aurora-silicon/linux/pull/7392) | VP9 at normal speed costs one decoder interrupt per frame instead of two, and the picture still matches software decoding exactly |
| `display` | [#7636](https://github.com/aurora-silicon/linux/pull/7636) | Display firmware messages take fewer worker runs than there are messages, before and after a suspend. The first version of this check was wrong; the corrected one found almost no saving on this Mac |
| `cpufreq` | [#7427](https://github.com/aurora-silicon/linux/pull/7427), [#7641](https://github.com/aurora-silicon/linux/pull/7641) | Clocks still rise and fall as before. M2 never parks clusters, so this only shows nothing got worse |

## Repeating a result

**Just the checks.** Boot the kernel you want to test, then run the ones you need as root:

```sh
sudo rows/test --rehearse irq psimon
```

They print one line of JSON each: `completed` means the check ran, `effect` means the change's effect was seen. They read
fixed device addresses and CPU numbers, so expect to edit the top of the file for any other Mac. They briefly change
settings such as CPU governor, Bluetooth power and interrupt masks, and put them back. The Wi-Fi checks join a hotspot
named `iPhone`, stop Tailscale and block other outgoing Wi-Fi traffic while they run.

**The same kernel.** Each `results/<date>/<trial>/trial.json` names the `main` commit, the PR head, the command line and
the version of `rows/test` that ran:

```sh
git fetch origin pull/7652/head
git checkout <main>
git merge --no-ff <pr_head>
```

The merge commit's ID will differ from `kernel_commit`; its contents should not. Start from `config.input`.

**The whole chain, on this Mac:**

```sh
./build wfnap2 && factory/prepare wfnap2         # per trial, no root
sudo rows/test --rehearse wifi_nap               # no restart; must complete
factory/queue --cleanup wfmn02 wfnap2            # one approval: install, arm the first
#                                                  restart once, then leave it alone
factory/report                                   # every trial: passed, failed, never ran or unknown
```

After arming, `factory/queue` lists every boot in order: its name, the stage it reaches, whether someone has to log in, what
it shows on screen, and what we learn from it. `factory/plan` shows the list again. The descriptions come from a small file per trial,
`trials/<trial>/about`:

```
name=Screen updates, with the fix
learn=Whether the screen still works after a suspend
screen=A moving test pattern, then black for about 10 seconds
before=Only if something must be done before the restart, such as unplugging the dock
you=Only if someone has to do something during the boot, such as sign in
```

A trial is armed at most once. If a trial kernel dies before Linux starts, the queue ends there and the Mac should return
to its known-good kernel. That recovery path has not been needed in a batch yet.

## What is not here

A full build also needs files I don't publish: the known-good kernel's boot files, device tree and display driver
(`factory/seed`), copies of Omarchy's initramfs settings (`factory/conf.d`), and a private helper that adds a camera
module. Kernel logs are left out too, because they name networks and devices.

The scripts, checks and guide were written with AI coding agents, and run on my own Mac.

[MIT license](LICENSE). `config.input` is a Linux kernel configuration and follows the kernel's license.
