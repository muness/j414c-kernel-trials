#!/usr/bin/python3 -I
"""render.py <trial> <release> <outdir> [KEY=VALUE ...]: render the boot-time files of one trial.

Production (what package installs): installed paths, real reboot commands. The rehearsal
overrides ALARMSTOP, ROOT (prefix of every path the scripts touch: /proc, /sys, /boot, /boot/efi, /var/lib,
/usr/local/lib, /usr/lib/modules), PARTCHECK, REBOOT, FORCE, GRACE and LIMIT to run the same
scripts against a fake root. LIMIT is the test limit in seconds (1-300, default 40); the alarm
backstop fires LIMIT + 20 s after the test service starts."""
from pathlib import Path
import re
import shutil
import sys

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
from common import NAME, require

TEMPLATES = {'marker': 0o755, 'run': 0o755, 'alarm': 0o755,
             'return.service': 0o644, 'test.service': 0o644, 'alarm.service': 0o644}


def params(trial, release, overrides=()):
    p = {'TRIAL': trial, 'REL': release, 'ROOT': '', 'LIMIT': '40', 'STAY': '0', 'GRACE': '30', 'PARTCHECK': 'True',
         'REBOOT': 'systemctl --no-block reboot', 'FORCE': 'systemctl reboot --force --force',
         'ALARMSTOP': f'systemctl stop j414c-{trial}-alarm.service'}
    for item in overrides:
        key, _, value = item.partition('=')
        require(key in p and key not in ('TRIAL', 'REL'), 'unknown override ' + key)
        p[key] = value
    require(p['LIMIT'].isdigit() and 1 <= int(p['LIMIT']) <= 300, 'LIMIT is 1-300 seconds')
    require(p['STAY'] in ('0', '1'), 'STAY is 0 or 1')
    require(p['GRACE'].isdigit() and p['PARTCHECK'] in ('True', 'False'), 'bad GRACE or PARTCHECK')
    p['ALARM'] = str(int(p['LIMIT']) + 20)
    # systemd never stops the wrapper before the alarm has had its chance.
    p['RUNMAX'] = str(int(p['ALARM']) + 10)
    p['LIB'] = f"{p['ROOT']}/usr/local/lib/j414c-{trial}"
    p['STATE'] = f"{p['ROOT']}/var/lib/j414c-{trial}"
    return p


def render(trial, release, out, overrides=()):
    require(NAME.fullmatch(trial) is not None and re.fullmatch(r'[0-9A-Za-z.+_-]+', release) is not None, 'bad trial or release')
    p = params(trial, release, overrides)
    out.mkdir(parents=True, exist_ok=False)
    for name, mode in TEMPLATES.items():
        text = (HERE / 'templates' / name).read_text()
        for key, value in p.items():
            text = text.replace(f'@{key}@', value)
        require(not re.search(r'@[A-Z]+@', text), 'unrendered field in ' + name)
        target = out / (f'j414c-{trial}-{name}' if name.endswith('.service') else name)
        target.write_text(text)
        target.chmod(mode)
    shutil.copyfile(HERE / 'snapshot', out / 'snapshot')
    (out / 'snapshot').chmod(0o755)


if __name__ == '__main__':
    require(len(sys.argv) >= 4, __doc__)
    render(sys.argv[1], sys.argv[2], Path(sys.argv[3]), sys.argv[4:])
