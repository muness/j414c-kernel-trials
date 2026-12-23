# Results

## 2026-12-23

Five batches on `main` `9f68cf94d437`, 23 boots, one boot per trial. Docked and on power. Nothing here measures power.

| PR | Trial | Plain `main` | With the change | Posted |
|---|---|---|---|---|
| [#7700](https://github.com/aurora-silicon/linux/pull/7700) SD reader | `sd7700` | Never sleeps | Sleeps when empty, 10/10 wakes | [row](https://github.com/aurora-silicon/linux/pull/7700#issuecomment-8000566055) |
| [#7648](https://github.com/aurora-silicon/linux/pull/7648) Bluetooth off | `bt7648` | Never sleeps | Sleeps 10/10, works again after | [row](https://github.com/aurora-silicon/linux/pull/7648#issuecomment-8000563179) |
| [#7347](https://github.com/aurora-silicon/linux/pull/7347) Bluetooth in suspend | `bt7347` | Stays awake | Sleeps, works after waking | [row](https://github.com/aurora-silicon/linux/pull/7347#issuecomment-8000564967) |
| [#7639](https://github.com/aurora-silicon/linux/pull/7639) pressure monitor | `ps7639` | Allowed on all CPUs | Efficiency cores only | [row](https://github.com/aurora-silicon/linux/pull/7639#issuecomment-8000563723) |
| [#7638](https://github.com/aurora-silicon/linux/pull/7638) interrupts | `irthr2` | Thread ignores the mask | Thread moves to the efficiency cores | [row](https://github.com/aurora-silicon/linux/pull/7638#issuecomment-8003098033) |
| [#7652](https://github.com/aurora-silicon/linux/pull/7652) Wi-Fi nap | `wfnap2` | 20 ms | 10 ms | [row](https://github.com/aurora-silicon/linux/pull/7652#issuecomment-8003098509) |
| [#7352](https://github.com/aurora-silicon/linux/pull/7352) Wi-Fi idle | `wfidl2` | Already settles | Settles. This Mac doesn't have the problem | [row](https://github.com/aurora-silicon/linux/pull/7352#issuecomment-8003098931) |
| [#7640](https://github.com/aurora-silicon/linux/pull/7640) idle task placement | `ea7640` | 60/60 on efficiency cores | 57/60. No gain | [row](https://github.com/aurora-silicon/linux/pull/7640#issuecomment-8000565465) |
| [#7641](https://github.com/aurora-silicon/linux/pull/7641) CPU frequency | `cf7641` | Same | Same. No benefit expected on M2 | [row](https://github.com/aurora-silicon/linux/pull/7641#issuecomment-8000564335) |
| [#7427](https://github.com/aurora-silicon/linux/pull/7427) CPU frequency | `cf7427` | Same | Same | Not posted: that version had a known bug |
| [#7392](https://github.com/aurora-silicon/linux/pull/7392) video decoding | `vd7392` | 2.02 interrupts per frame | 1.14 at normal speed, same picture | [row](https://github.com/aurora-silicon/linux/pull/7392#issuecomment-8003954565) |
| [#7636](https://github.com/aurora-silicon/linux/pull/7636) display messages | `dcmsg2` | 1213 high-priority worker runs in 5 s, one per message | 1215 normal-priority runs. Almost nothing is batched | [row](https://github.com/aurora-silicon/linux/pull/7636#issuecomment-8007991729) |

In #7636's own boot, the trial is marked failed because the check asks for at least 20% fewer runs than messages.

The plain `main` boots are `rwmain`, `rwslp1` (suspend), `wfmain`, `wfmn02`, `dsmain` and `dsmn02`.

### U-Boot: the built-in keyboard

Two more batches, 4 boots, on the plain `main` kernel, undocked, with someone at the keyboard. They test
[u-boot#163](https://github.com/aurora-silicon/u-boot/pull/163) on firmware **13.5 only** and say nothing about 27.2, the
firmware that PR is for.

| | `ub163q`: the PR unchanged | `ub163b`: the PR plus [a 13.5 check](2026-12-23/ub163b/source.diff) |
|---|---|---|
| U-Boot registers the built-in keyboard | No | Yes |
| Keys work in U-Boot's menu | No | Yes |
| Keyboard and trackpad work in Linux | Yes | Yes |
| Keyboard controller crashes | 0 | 0 |

One boot of each. The menu is U-Boot's own `bootmenu`, not Limine. Posted: [row](https://github.com/aurora-silicon/u-boot/pull/163#issuecomment-8009092145).

### Runs that don't count

| Trial | Why |
|---|---|
| `rwmain`, Bluetooth check only | `bluetoothctl power on` hung for 20 s. It completed on plain `main` in `wfmain`: 10/10 on and off, never asleep |
| `ir7638` | Passed, but none of the interrupts it tried has a handler thread, which is what the change affects. Replaced by `irthr2` |
| `irthr1` | The check started before the Wi-Fi device existed. Replaced by `irthr2` |
| `wfmain` (Wi-Fi checks), `wf7652`, `wf7352` | The desktop's power hook had switched Wi-Fi power saving off, so the code under test never ran. Replaced by `wfmn02`, `wfnap2` and `wfidl2` |
| `dc7636`, and the display check in `dsmain` | Marked as passed, but the check was wrong: it counted messages from the docked monitors too, watched the wrong display processors for interrupts, and only showed that work moved to a new queue, not that there was less of it. The screen did work before and after a suspend. Replaced by `dsmn02` and `dcmsg2` |
| `ub163p`, `ub163a` (menu check only) | U-Boot's menu ran behind the Aura logo, so nobody could use it. Keyboard and trackpad worked in Linux, without a crash. Replaced by `ub163q` and `ub163b` |

### Files

Each trial has `facts.json` (measurements), `trial.json` (exactly what was booted), `status` and `breadcrumbs` (how the
boot went). `tests/` holds the versions of the check script that were used; `trial.json` says which one.
