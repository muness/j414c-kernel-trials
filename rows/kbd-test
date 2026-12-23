#!/usr/bin/python3
"""Do the built-in keyboard and trackpad work in U-Boot's menu and then in Linux?

The Linux half of a U-Boot trial (trials/<t>/uboot). U-Boot left two answers in /chosen: whether it
registered the built-in keyboard (aurora,kbd-dev) and whether its menu got keys from it
(aurora,kbd-test). This asks on the screen for key presses and for a finger on the trackpad,
counts only events from the built-in devices, and looks for a crash of their controller (the MTP).
Passes when the menu did what this U-Boot should do, both devices work and the MTP did not crash.
Which keys were pressed is not recorded. `--rehearse` runs the Linux half in a terminal of the home
kernel and leaves the desktop alone."""
import fcntl
import json
import os
import re
import select
import struct
import subprocess
import sys
import time
from pathlib import Path

# What U-Boot should report on 13.5 firmware (registered, keys): #163 leaves the MTP to Linux, ours starts it.
TRIALS = {'ub163q': ('no', 'none'), 'ub163b': ('up', 'keys')}
CHOSEN = Path('/proc/device-tree/chosen')
EVENT = struct.Struct('llHHi')
EV_KEY, EV_ABS, BTN_MISC, EVIOCGRAB = 1, 3, 0x100, 0x40044590
KEYS, TOUCHES, WAIT = 5, 40, 60
REHEARSAL = sys.argv[1:] == ['--rehearse']
CRASH = re.compile(r'2a9400000\.mtp.*(?:crash|abort|panic)|(?:dockchannel|2a9b30000).*(?:timed? ?out|failed|error)', re.I)


def chosen(name):
    try:
        return (CHOSEN / name).read_bytes().rstrip(b'\0').decode()
    except OSError:
        return None


def device(name):
    for d in Path('/sys/class/input').glob('event*'):
        try:
            if (d / 'device/name').read_text().strip() == name:
                return Path('/dev/input') / d.name
        except OSError:
            continue
    return None


def show(*lines):
    print(' | '.join(line for line in lines if line), flush=True)
    if REHEARSAL:
        return
    try:
        with open('/dev/tty1', 'w') as tty:
            tty.write('\033[2J\033[6;1H' + ''.join(f'        {line}\r\n\r\n' for line in lines))
    except OSError as e:
        print(f'no message on screen: {e}', flush=True)


def count(name, enough, wanted, *text):
    """Events of the built-in device `name` until there are enough or the time is up."""
    deadline = time.monotonic() + 10
    while not (path := device(name)) and time.monotonic() < deadline:
        time.sleep(0.5)
    if not path:
        return {'present': False, 'events': 0}
    seen, shown = 0, None
    deadline = time.monotonic() + WAIT
    with open(path, 'rb', buffering=0) as f:
        fcntl.ioctl(f, EVIOCGRAB, 1)    # nothing typed here reaches a login prompt
        while seen < enough and (left := deadline - time.monotonic()) > 0:
            if shown != (now := (seen * 5 // enough, int(left) // 5)):
                shown = now
                show(*text, f'Seen so far: {min(100, seen * 100 // enough)} %.   Moves on in {int(left)} seconds.')
            if not select.select([f], [], [], 1)[0]:
                continue
            data = f.read(EVENT.size * 64)
            seen += sum(wanted(t, c, v) for _, _, t, c, v in EVENT.iter_unpack(data))
    return {'present': True, 'events': seen}


def main():
    if os.geteuid():
        sys.exit('needs root')
    trial = 'rehearsal' if REHEARSAL else os.environ['TRIAL']
    expected = (None, None) if REHEARSAL else TRIALS[trial]
    facts = {'trial': trial, 'kernel': os.uname().release, 'os_fw_version': chosen('asahi,os-fw-version'),
             'loader': Path('/sys/class/dmi/id/bios_version').read_text().strip(),
             'uboot_registered': chosen('aurora,kbd-dev'), 'registered_expected': expected[0],
             'menu_keyboard': chosen('aurora,kbd-test'), 'menu_expected': expected[1]}
    if not REHEARSAL:
        subprocess.run(['systemctl', 'stop', 'greetd'], capture_output=True, timeout=10)
        subprocess.run(['chvt', '1'], capture_output=True)
    facts['keyboard'] = count('Apple MTP keyboard', KEYS, lambda t, c, v: t == EV_KEY and c < BTN_MISC and v == 1,
                              f'{trial}: STEP 1 of 2, KEYBOARD', 'Press any 5 letter keys on the BUILT-IN keyboard.')
    facts['trackpad'] = count('Apple MTP multi-touch', TOUCHES, lambda t, c, v: t == EV_ABS,
                              f'{trial}: STEP 2 of 2, TRACKPAD', 'Draw circles with one finger on the BUILT-IN trackpad.')
    log = subprocess.run(['dmesg'], capture_output=True, text=True, timeout=10).stdout
    faults = [line for line in log.splitlines() if CRASH.search(line)]
    facts['mtp_faults'] = len(faults)
    print(*faults[:20], sep='\n', flush=True)
    facts['linux_ok'] = facts['keyboard']['events'] >= KEYS and facts['trackpad']['events'] >= TOUCHES and not faults
    if not REHEARSAL:
        Path('facts.json').write_text(json.dumps(facts, indent=1) + '\n')
    print(json.dumps(facts), flush=True)
    show(f'{trial}: DONE',
         f'U-Boot found the built-in keyboard: {({"up": "yes", "no": "no"}).get(facts["uboot_registered"], "not asked")}',
         f'Boot menu keyboard: {({"keys": "works", "none": "no key arrived"}).get(facts["menu_keyboard"], "not asked")}',
         f'Linux keyboard: {"works" if facts["keyboard"]["events"] >= KEYS else "NO KEYS SEEN"}',
         f'Linux trackpad: {"works" if facts["trackpad"]["events"] >= TOUCHES else "NO TOUCH SEEN"}',
         f'Controller faults in the log: {len(faults)}', '' if REHEARSAL else 'Restarting by itself.')
    if not REHEARSAL:
        time.sleep(5)
    return 0 if facts['linux_ok'] and (REHEARSAL or (facts['uboot_registered'], facts['menu_keyboard']) == expected) else 1


if __name__ == '__main__':
    sys.exit(main())
