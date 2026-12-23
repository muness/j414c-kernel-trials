#!/usr/bin/python3
"""Hardware rows for power PRs: the same probes on a plain main kernel and on main plus one PR.

A PR's trial runs that PR's probe and passes only if its effect is seen. The control runs every
probe and passes when they all completed; its numbers are the "before" column. Everything changed
here is put back, so `sudo rows/test --rehearse [probe...]` can run on the home kernel first.
Writes facts.json. No device addresses or network names are recorded."""
import ctypes
import json
import os
import re
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

PCI = Path('/sys/bus/pci/devices')
SD, SD_PORT = PCI / '0000:02:00.0', PCI / '0000:00:01.0'
BT = PCI / '0000:01:00.1'
TRACE = Path('/sys/kernel/tracing')
LITTLE, BIG = {0, 1, 2, 3}, 8
TRIALS = {
    'rwmain': ['sd', 'bt_off', 'psimon', 'irq', 'eas', 'cpufreq'],
    'rwslp1': ['bt_sleep'], 'wfmain': ['wifi_nap', 'wifi_idle', 'irq', 'bt_off'],
    'sd7700': ['sd'], 'bt7648': ['bt_off'], 'wf7652': ['wifi_nap'], 'wf7352': ['wifi_idle'],
    'ps7639': ['psimon'], 'ir7638': ['irq'], 'irthr1': ['irq'], 'ea7640': ['eas'],
    'cf7427': ['cpufreq'], 'cf7641': ['cpufreq'], 'bt7347': ['bt_sleep'],
    'wfmn02': ['irq', 'wifi_nap', 'wifi_idle'], 'irthr2': ['irq'], 'wfnap2': ['wifi_nap'], 'wfidl2': ['wifi_idle'],
    'dsmain': ['video', 'display'], 'vd7392': ['video'], 'dc7636': ['display'],
    'dsmn02': ['display'], 'dcmsg2': ['display'],
}
CONTROLS = {'rwmain', 'rwslp1', 'wfmain', 'wfmn02', 'dsmain', 'dsmn02'}
HOTSPOT = 'iPhone'    # NetworkManager profile: the home network never gets quiet enough for the Wi-Fi probes


def read(path):
    return Path(path).read_text().strip()


def sh(*cmd, timeout=20):
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)


def wait(condition, seconds, step=0.1):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(step)
    return bool(condition())


def power(dev):
    return {'power_state': read(dev / 'power_state'), 'runtime_status': read(dev / 'power/runtime_status'),
            'control': read(dev / 'power/control'), 'suspended_ms': int(read(dev / 'power/runtime_suspended_time'))}


@contextmanager
def setting(path, value):
    old = read(path)
    Path(path).write_text(value)
    try:
        yield
    finally:
        Path(path).write_text(old)


@contextmanager
def schedutil():
    paths = sorted(Path('/sys/devices/system/cpu/cpufreq').glob('policy*/scaling_governor'))
    old = [read(p) for p in paths]
    try:
        for p in paths:
            p.write_text('schedutil')
        time.sleep(1)
        yield
    finally:
        for p, value in zip(paths, old):
            p.write_text(value)


def kprobe_command(line):
    # Not open(..., 'a'): Python then seeks to the end, which kprobe_events rejects with EINVAL.
    # Not 'w' either: truncating clears every probe on the system.
    fd = os.open(TRACE / 'kprobe_events', os.O_WRONLY | os.O_APPEND)
    try:
        os.write(fd, line.encode() + b'\n')
    finally:
        os.close(fd)


@contextmanager
def tracing(events, kprobes=()):
    """A private trace instance; yields a function returning the lines recorded so far."""
    if not (TRACE / 'instances').is_dir():
        sh('mount', '-t', 'tracefs', 'tracefs', str(TRACE))
    inst = TRACE / 'instances/rows'
    control = TRACE / 'kprobe_events'
    try:
        for probe in kprobes:
            kprobe_command(probe)
        inst.mkdir(exist_ok=True)
        (inst / 'buffer_size_kb').write_text('4096')
        for event in events:
            (inst / 'events' / event / 'enable').write_text('1')
        (inst / 'trace').write_text('')
        yield lambda: [s for s in (inst / 'trace').read_text().splitlines() if s and not s.startswith('#')]
    finally:
        if inst.is_dir():
            for event in events:
                if (inst / 'events' / event).is_dir():
                    (inst / 'events' / event / 'enable').write_text('0')
            inst.rmdir()
        for probe in kprobes:
            name = probe.split()[0].split(':', 1)[1]
            if name in control.read_text():
                kprobe_command(f'-:{name}')


# linux#7700: an empty slot lets the reader and its root port sleep, and it comes back each time.
def sd():
    wait(lambda: power(SD)['runtime_status'] == 'suspended', 10)
    facts = {'reader': power(SD), 'port': power(SD_PORT), 'cycles': 0}
    asleep = facts['reader']['power_state'] == 'D3hot' and facts['port']['runtime_status'] == 'suspended'
    if asleep:
        for _ in range(10):
            (SD / 'power/control').write_text('on')
            awake = wait(lambda: read(SD / 'power_state') == 'D0', 3)
            (SD / 'power/control').write_text('auto')
            if not (awake and wait(lambda: read(SD / 'power_state') == 'D3hot', 5)):
                break
            facts['cycles'] += 1
    return asleep and facts['cycles'] == 10, facts


def bluetooth(state):
    try:
        sh('bluetoothctl', 'power', state)
    except subprocess.TimeoutExpired:
        return False
    return wait(lambda: f"Powered: {'yes' if state == 'on' else 'no'}" in sh('bluetoothctl', 'show').stdout, 10, 0.3)


def bt_scan():
    """Devices heard during this scan; `bluetoothctl devices` would also list ones cached from before."""
    out = sh('bluetoothctl', '--timeout', '8', 'scan', 'on', timeout=15).stdout
    return len(set(re.findall(r'Device ((?:[0-9A-F]{2}:){5}[0-9A-F]{2}) (?:RSSI|ManufacturerData)', out)))


# linux#7648: switched off, the Bluetooth function sleeps; switched on, it works again.
def bt_off():
    facts = {'ready': wait(lambda: 'Powered:' in sh('bluetoothctl', 'show').stdout, 20, 0.5)}
    was_on = 'Powered: yes' in sh('bluetoothctl', 'show').stdout
    try:
        facts['on'], facts['off'], facts['d3hot'] = 0, 0, 0
        for i in range(10):
            on, off = bluetooth('on'), bluetooth('off')
            facts['on'] += on
            facts['off'] += off
            if not (on and off):    # plain main has hung here; one hang is the finding
                facts['stuck'] = {'cycle': i + 1, 'on': on, 'off': off}
                break
            # A kernel without the fix never gets there: do not wait again once it has missed.
            facts['d3hot'] += wait(lambda: read(BT / 'power_state') == 'D3hot', 4 if facts['d3hot'] == facts['off'] - 1 else 0)
        facts['while_off'] = power(BT)
        facts['on_after'] = bluetooth('on')
        facts['while_on'] = power(BT)
        facts['devices_seen'] = bt_scan()
    finally:
        bluetooth('on' if was_on else 'off')
    ok = facts['on'] == facts['off'] == facts['d3hot'] == 10 and facts['on_after'] and \
        facts['while_on']['power_state'] == 'D0' and facts['devices_seen'] > 0
    return ok, facts


IOVARS = [f'p:rows/{tag} brcmfmac:{fn} name=+0(%x1):string val=+0(%x2):u32'
          for tag, fn in (('set', 'brcmf_fil_iovar_data_set'), ('setfw', 'brcmf_fil_iovar_data_set_fwerr'))]
IOVAR_EVENTS = ['rows/set', 'rows/setfw']


def writes(lines, name):
    """(timestamp, value) of every write of one firmware setting."""
    found = []
    for line in lines:
        m = re.search(r'\s(\d+\.\d+): .*name="([^"]*)" val=(\d+)', line)
        # The wrapper calls the _fwerr function, so one write can hit both probes back to back.
        if m and m[2] == name and not (found and float(m[1]) - found[-1][0] < 0.0005):
            found.append((float(m[1]), int(m[3])))
    return found


def carrier():
    try:
        return read('/sys/class/net/wlan0/carrier') == '1'
    except OSError:    # not created yet (a trial starts before the Wi-Fi driver is ready), or still down
        return False


def wifi_gateway(hotspot):
    """Wait for wlan0, on the hotspot when asked, and return its gateway."""
    def joined():
        if sh('nmcli', '-g', 'GENERAL.CONNECTION', 'device', 'show', 'wlan0').stdout.strip() == HOTSPOT:
            return True
        # Activation fails at once for a network missing from the latest scan, so scan first.
        seen = sh('nmcli', '-g', 'SSID', 'device', 'wifi', 'list', 'ifname', 'wlan0', '--rescan', 'yes', timeout=30).stdout
        return HOTSPOT in seen.splitlines() and sh('nmcli', '-w', '15', 'connection', 'up', HOTSPOT).returncode == 0

    if hotspot and not wait(joined, 90, 2):
        raise RuntimeError(f'inconclusive: could not join {HOTSPOT}')
    route = ('ip', '-4', 'route', 'show', 'default', 'dev', 'wlan0')
    if not wait(lambda: carrier() and 'via' in sh(*route).stdout, 45, 0.5):
        raise RuntimeError('wlan0 did not connect')
    return sh(*route).stdout.split('via ')[1].split()[0]


@contextmanager
def only_gateway(gateway):
    """Drop what this Mac sends on wlan0 (mDNS, IPv6 internet) before the driver counts it, except to the gateway."""
    rules = (('iptables', '!', '-d', gateway), ('ip6tables', '!', '-p', 'ipv6-icmp'))
    added = []
    try:
        for tool, *match in rules:
            out = sh(tool, '-w', '-I', 'OUTPUT', '-o', 'wlan0', *match, '-j', 'DROP')
            if out.returncode:
                raise RuntimeError(f'{tool}: {out.stderr.strip()}')
            added.append((tool, *match))
        yield
    finally:
        for tool, *match in added:
            sh(tool, '-w', '-D', 'OUTPUT', '-o', 'wlan0', *match, '-j', 'DROP')


def power_save():
    return sh('iw', 'dev', 'wlan0', 'get', 'power_save').stdout.split(':')[-1].strip()


def hold_power_save():
    """On AC, Omarchy's hook switches power save off about a second after each connection: set it until it stays."""
    steady = 0
    for _ in range(40):
        if power_save() == 'on':
            steady += 1
            if steady == 6:
                return
        else:
            steady = 0
            sh('iw', 'dev', 'wlan0', 'set', 'power_save', 'on')
        time.sleep(1)
    raise RuntimeError('inconclusive: Wi-Fi power save would not stay on')


@contextmanager
def quiet_wifi():
    """On the hotspot, power save on, no Tailscale chatter; yields the gateway."""
    gateway = wifi_gateway(hotspot=True)
    saving = 'on' if power_save() == 'on' else 'off'
    tailscale = sh('systemctl', 'is-active', 'tailscaled').stdout.strip() == 'active'
    try:
        hold_power_save()
        if tailscale:
            sh('systemctl', 'stop', 'tailscaled')
        with only_gateway(gateway):
            yield gateway
            if power_save() != 'on':
                raise RuntimeError('inconclusive: Wi-Fi power save was switched off during the test')
    finally:
        sh('iw', 'dev', 'wlan0', 'set', 'power_save', saving)
        if tailscale:
            sh('systemctl', 'start', 'tailscaled')


def frames():
    return sum(int(read(f'/sys/class/net/wlan0/statistics/{d}_packets')) for d in ('rx', 'tx'))


def longest_quiet(limit, seconds):
    """Longest run of one-second samples with at most `limit` frames; the driver needs three in a row."""
    best = run = 0
    last = frames()
    for _ in range(seconds):
        time.sleep(1)
        now = frames()
        run = run + 1 if now - last <= limit else 0
        best, last = max(best, run), now
    return best


# linux#7652: with about 4 frames/s of keepalive traffic the firmware gets the 10 ms sleep return.
def wifi_nap():
    facts = {'rounds': []}
    with quiet_wifi() as gateway, tracing(IOVAR_EVENTS, IOVARS) as lines:
        for _ in range(2):
            # -I: a dock's Ethernet is the preferred route to the same gateway.
            sh('ping', '-I', 'wlan0', '-q', '-i', '0.01', '-w', '4', gateway)    # busy: both kernels go to 20 ms
            busy_end, before, start = len(lines()), frames(), time.monotonic()
            ping = subprocess.Popen(['ping', '-I', 'wlan0', '-q', '-i', '0.5', '-w', '20', gateway],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
            quiet = longest_quiet(8, 19)
            reply = ping.communicate(timeout=10)[0]
            rate = (frames() - before) / (time.monotonic() - start)
            slow = [v for _, v in writes(lines()[busy_end:], 'pm2_sleep_ret')]
            loss, rtt = re.search(r'([\d.]+)% packet loss', reply), re.search(r'= ([\d./]+) ms', reply)
            facts['rounds'].append({'frames_per_s': round(rate, 1), 'quiet_s': quiet, 'pm2_sleep_ret_writes': slow,
                                    'loss_pct': loss and float(loss[1]), 'rtt_min_avg_max_mdev_ms': rtt and rtt[1]})
        facts['all_pm2_sleep_ret_writes'] = [v for _, v in writes(lines(), 'pm2_sleep_ret')]
    if not facts['all_pm2_sleep_ret_writes']:    # the busy pings alone change it on every kernel
        raise RuntimeError(f'inconclusive: the nap code never ran: {facts["rounds"]}')
    if max(r['quiet_s'] for r in facts['rounds']) < 5:
        raise RuntimeError(f'inconclusive: other traffic kept the link above 8 frames/s: {facts["rounds"]}')
    return any(10 in r['pm2_sleep_ret_writes'] for r in facts['rounds']), facts


# linux#7352: an idle link settles instead of repeating the same firmware settings every second.
def wifi_idle():
    with quiet_wifi() as gateway, tracing(IOVAR_EVENTS, IOVARS) as lines:
        sh('ping', '-I', 'wlan0', '-q', '-i', '0.01', '-w', '3', gateway)
        time.sleep(15)
        settled, before = len(lines()), frames()
        quiet = longest_quiet(2, 30)
        late = lines()[settled:]
        facts = {'frames_per_s': round((frames() - before) / 30, 1), 'seconds': 30, 'quiet_s': quiet}
        if quiet < 5:
            raise RuntimeError(f'inconclusive: other traffic kept the link above 2 frames/s: {facts}')
        for name in ('bcn_li_bcn', 'bcn_li_dtim', 'pm2_bcn_sleep_ret'):
            facts[name + '_writes'] = len(writes(late, name))
            facts[name + '_ever'] = len(writes(lines(), name))
        facts['pm2_sleep_ret_ever'] = len(writes(lines(), 'pm2_sleep_ret'))
    if not facts['pm2_sleep_ret_ever']:
        raise RuntimeError(f'inconclusive: the nap code never ran: {facts}')
    # Without a single DTIM write the idle path never ran and the count above proves nothing.
    return facts['bcn_li_dtim_ever'] > 0 and facts['bcn_li_dtim_writes'] + facts['pm2_bcn_sleep_ret_writes'] <= 4, facts


def threads(comm):
    found = set()
    for p in Path('/proc').glob('[0-9]*/comm'):
        try:
            if p.read_text().startswith(comm):
                found.add(int(p.parent.name))
        except OSError:
            pass
    return found


# linux#7639: a pressure monitor started from a big core runs on the little ones.
def psimon():
    group = Path('/sys/fs/cgroup/rows-psi')
    before, load, fd = threads('psimon'), [], None
    mine = os.sched_getaffinity(0)
    try:
        group.mkdir(exist_ok=True)
        os.sched_setaffinity(0, {BIG})
        fd = os.open(group / 'cpu.pressure', os.O_RDWR | os.O_NONBLOCK)
        os.write(fd, b'some 100000 1000000\0')
        for _ in range(2):    # two spinners on one CPU: constant pressure, so the monitor keeps polling
            p = subprocess.Popen(['taskset', '-c', '5', 'sh', '-c', 'while :; do :; done'])
            load.append(p)
            (group / 'cgroup.procs').write_text(str(p.pid))
        time.sleep(0.3)
        new = threads('psimon') - before
        if len(new) != 1:
            raise RuntimeError(f'expected one new psimon, found {len(new)}')
        pid = new.pop()
        cpus = []
        for _ in range(60):
            cpus.append(int(read(f'/proc/{pid}/stat').rsplit(')', 1)[1].split()[36]))
            time.sleep(0.1)
        allowed = re.search(r'Cpus_allowed_list:\s*(\S+)', read(f'/proc/{pid}/status'))[1]
        switches = int(re.search(r'\nvoluntary_ctxt_switches:\s*(\d+)', read(f'/proc/{pid}/status'))[1])
    finally:
        os.sched_setaffinity(0, mine)
        for p in load:
            p.kill()
            p.wait()
        if fd is not None:
            os.close(fd)
        if group.is_dir():
            wait(lambda: not read(group / 'cgroup.procs'), 5)
            group.rmdir()
    facts = {'allowed': allowed, 'wakeups': switches, 'samples_on': {str(c): cpus.count(c) for c in sorted(set(cpus))}}
    return allowed == '0-3' and set(cpus) <= LITTLE and switches > 5, facts


# linux#7638: asking for the little cores is reflected in where an interrupt's handler thread runs.
# The Wi-Fi interrupt has a handler thread and pings fire it; the thread takes a new mask only when it runs.
def irq():
    gateway = wifi_gateway(hotspot=False)
    d = next(d for d in Path('/sys/kernel/irq').iterdir() if read(d / 'actions') == 'brcmf_pcie_intr')
    proc = Path('/proc/irq') / d.name
    pid = threads(f'irq/{d.name}-').pop()

    def fired():
        return sum(map(int, read(d / 'per_cpu_count').split(',')))

    def look():
        start = fired()
        ping = subprocess.Popen(['ping', '-I', 'wlan0', '-q', '-i', '0.01', '-w', '3', gateway],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
        time.sleep(0.5)
        cpus = []
        while ping.poll() is None:
            cpus.append(int(read(f'/proc/{pid}/stat').rsplit(')', 1)[1].split()[36]))
            time.sleep(0.05)
        return {'effective': read(proc / 'effective_affinity_list'),
                'thread_allowed': re.search(r'Cpus_allowed_list:\s*(\S+)', read(f'/proc/{pid}/status'))[1],
                'thread_on': {str(c): cpus.count(c) for c in sorted(set(cpus))}, 'fired': fired() - start}

    facts = {'irq': f'{d.name} brcmf_pcie_intr', 'chip': read(d / 'chip_name'), 'default': look()}
    with setting(proc / 'smp_affinity_list', '0-3'):
        facts['asked_0-3'] = after = look()
    if after['fired'] < 50:
        raise RuntimeError(f'inconclusive: the interrupt hardly fired: {facts}')
    return after['effective'] == after['thread_allowed'] == '0-3' and {int(c) for c in after['thread_on']} <= LITTLE, facts


# linux#7640: a nearly idle task that slept on an idle big core wakes on a little one.
def eas():
    getcpu = ctypes.CDLL(None).sched_getcpu
    everywhere = os.sched_getaffinity(0)
    with schedutil():
        facts = {'energy_aware': read('/proc/sys/kernel/sched_energy_aware'), 'wakes': 0, 'on_little': 0}
        if facts['energy_aware'] != '1':
            raise RuntimeError('energy-aware scheduling is not active')
        for _ in range(100):    # let this task's utilisation estimate decay to nothing
            time.sleep(0.05)
        for _ in range(60):
            os.sched_setaffinity(0, {BIG})
            time.sleep(0.05)
            os.sched_setaffinity(0, everywhere)
            time.sleep(0.15)
            facts['wakes'] += 1
            facts['on_little'] += getcpu() in LITTLE
        util = re.search(r'util_est\S*\s*:\s*(\d+)', read('/proc/self/sched') if Path('/proc/self/sched').exists() else '')
        facts['util_est'] = util and int(util[1])
    return facts['on_little'] >= 45, facts


# linux#7427, linux#7641: M1 to M3 never park clusters, so this only shows nothing got worse.
def cpufreq():
    facts = {'idle_seconds': 15}
    with schedutil():
        with tracing(['timer/hrtimer_expire_entry']) as lines:
            time.sleep(facts['idle_seconds'])
            facts['verify_timer_fired_idle'] = sum('function=apple_soc_cpufreq_verify' in s for s in lines())
        for policy in sorted(Path('/sys/devices/system/cpu/cpufreq').glob('policy*')):
            cpu = read(policy / 'affected_cpus').split()[-1]
            spin = subprocess.Popen(['taskset', '-c', cpu, 'timeout', '2', 'sh', '-c', 'while :; do :; done'])
            time.sleep(1.5)
            busy = int(read(policy / 'scaling_cur_freq'))
            spin.wait(timeout=5)
            time.sleep(1)
            facts[policy.name] = {'busy_khz': busy, 'max_khz': int(read(policy / 'cpuinfo_max_freq')),
                                  'after_khz': int(read(policy / 'scaling_cur_freq'))}
    return all(f['busy_khz'] >= 0.8 * f['max_khz'] > f['after_khz'] for k, f in facts.items() if k.startswith('policy')), facts


# linux#7347: in suspend-to-idle the Bluetooth function sleeps when nothing may wake the Mac.
def bt_sleep():
    if not wait(lambda: 'Powered:' in sh('bluetoothctl', 'show').stdout, 20, 0.5):
        raise RuntimeError('no Bluetooth controller')
    was_on = 'Powered: yes' in sh('bluetoothctl', 'show').stdout
    facts, debug = {'paired': len(sh('bluetoothctl', 'devices', 'Paired').stdout.splitlines())}, Path('/proc/dynamic_debug/control')
    success = Path('/sys/power/suspend_stats/success')
    if not Path('/sys/class/rtc/rtc0/wakealarm').exists():
        raise RuntimeError('rtc0 cannot wake the Mac')    # rtc1 (macsmc) has no alarm on the J414c
    try:
        debug.write_text('file drivers/pci/pci-driver.c +p')
        for state in ('off', 'on'):
            bluetooth(state)
            time.sleep(3)
            slept, mark = int(read(success)), f'power rows: bluetooth {state}, suspending'
            Path('/dev/kmsg').write_text(mark + '\n')
            out = sh('rtcwake', '-d', 'rtc0', '-m', 'freeze', '-s', '15', timeout=60)
            lines = sh('dmesg').stdout.rsplit(mark, 1)[-1].splitlines()
            found = [s.rsplit(': ', 1)[1] for s in lines if BT.name in s and 'Sleep power state' in s]
            facts[state] = {'rtcwake_exit': out.returncode, 'slept': int(read(success)) - slept, 'bluetooth_asleep_in': found,
                            'bluetooth_errors': len([s for s in lines if 'hci_bcm4377' in s and re.search('error|fail|timeout', s, re.I)])}
        facts['devices_seen_after'] = bt_scan()
    finally:
        debug.write_text('file drivers/pci/pci-driver.c -p')
        bluetooth('on' if was_on else 'off')
    ok = facts['devices_seen_after'] > 0 and all(
        facts[s]['slept'] == 1 and facts[s]['bluetooth_asleep_in'] == ['D3hot'] and not facts[s]['bluetooth_errors'] for s in ('off', 'on'))
    return ok, facts


def interrupts(name):
    """Total count of the interrupts whose action name starts with `name`."""
    total = 0
    for line in Path('/proc/interrupts').read_text().splitlines()[1:]:
        fields = line.split()
        if fields[-1].startswith(name):
            total += sum(int(f) for f in fields[1:1 + os.cpu_count()] if f.isdigit())
    return total


@contextmanager
def clip(seconds):
    """A generated 1080p60 VP9 clip; yields its path."""
    path = Path('/run/rows-clip.webm')
    try:
        out = sh('ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', f'testsrc2=size=1920x1080:rate=60:duration={seconds}',
                 '-pix_fmt', 'yuv420p', '-c:v', 'libvpx-vp9', '-deadline', 'realtime', '-cpu-used', '8', '-row-mt', '1',
                 '-b:v', '6M', str(path), timeout=60)
        if out.returncode:
            raise RuntimeError(f'could not make the clip: {out.stderr[-200:]}')
        yield str(path)
    finally:
        path.unlink(missing_ok=True)


# linux#7392: VP9 played at normal speed costs one decoder interrupt per frame, not two.
def video():
    os.environ['LIBVA_DRIVER_NAME'] = 'v4l2_request'
    hardware = ('-hwaccel', 'vaapi', '-hwaccel_device', '/dev/dri/renderD128', '-hwaccel_output_format', 'vaapi')
    if not wait(lambda: Path('/dev/dri/renderD128').exists() and 'avd' in ''.join(
            p.read_text() for p in Path('/sys/class/video4linux').glob('*/name')), 20):
        raise RuntimeError('no video decoder')

    def decode(*args):
        before, start = interrupts('287080000.avd'), time.monotonic()
        out = sh('ffmpeg', '-loglevel', 'error', *args, timeout=60)
        errors = [s for s in out.stderr.splitlines() if not s.startswith('libva-v4l2request: ')]    # its status lines
        if out.returncode or errors:
            raise RuntimeError(f'decoding failed ({out.returncode}): {errors[-3:]}')
        return out.stdout.strip(), interrupts('287080000.avd') - before, round(time.monotonic() - start, 2)

    facts = {'frames': 600}
    with clip(10) as path:
        _, count, facts['normal_speed_s'] = decode('-re', *hardware, '-i', path, '-f', 'null', '-')
        facts['normal_speed_irqs_per_frame'] = round(count / 600, 2)
        full = [decode(*hardware, '-i', path, '-f', 'null', '-') for _ in range(3)]
        facts['full_speed_s'] = [f[2] for f in full]
        facts['full_speed_irqs_per_frame'] = [round(f[1] / 600, 2) for f in full]
        picture = decode(*hardware, '-i', path, '-vf', 'hwdownload,format=nv12,format=yuv420p', '-f', 'md5', '-')[0]
        facts['same_picture_as_software'] = picture == decode('-i', path, '-f', 'md5', '-')[0]
    if not count:
        raise RuntimeError(f'the hardware decoder was not used: {facts}')
    return facts['same_picture_as_software'] and facts['normal_speed_irqs_per_frame'] < 1.4, facts


def draw(path):
    """Put 300 moving frames on the built-in screen without a desktop; returns how it was done."""
    try:
        out = sh('mpv', '--no-config', '--vo=drm', '--drm-connector=eDP-1', '--hwdec=no', '--audio=no', '--msg-level=all=error',
                 path, timeout=30)
        if out.returncode == 0:
            return 'mpv'
    except subprocess.TimeoutExpired:
        pass
    if sh('systemctl', 'is-active', 'greetd').stdout.strip() == 'active':
        time.sleep(5)
        return 'desktop'    # a rehearsal: the desktop owns the screen, count whatever it draws
    with open('/dev/tty1', 'w') as tty:    # no player: redraw the text console 60 times a second instead
        for i in range(300):
            tty.write(f'\033[H' + (chr(65 + i % 26) * 200 + '\r\n') * 60)
            tty.flush()
            time.sleep(1 / 60)
    return 'console'


PANEL = '389c00000.dcp'    # the display processor of the built-in screen; docked monitors have their own
EARLY = 'dcp_recv_msg_early'    # linux#7636 only: takes in each message before a worker runs


def message_runs(lines):
    """Worker runs caused by the built-in screen's firmware messages, and where they ran."""
    found = {'high_priority_runs': 0, 'batch_runs': 0, 'on_little': 0, 'on_big': 0, 'all_messages': 0, 'all_batch_runs': 0}
    frames, waiting = {}, set()
    for line in lines:
        if m := re.search(r'workqueue_queue_work: work struct=(\S+) function=\S+(?: \[\w+\])? workqueue=(\S+)', line):
            found['all_batch_runs'] += m[2].startswith('dcp-iomfb-rx-')
            if m[2] in (f'rtkit-{PANEL}', f'dcp-iomfb-rx-{PANEL}'):
                found['batch_runs' if m[2].startswith('dcp') else 'high_priority_runs'] += 1
                waiting.add(m[1])
        elif m := re.search(r'\[(\d+)\].*workqueue_execute_start: work struct (\S+): ', line):
            if m[2] in waiting:
                waiting.remove(m[2])
                found['on_little' if int(m[1]) in LITTLE else 'on_big'] += 1
        elif m := re.search(r'drm_vblank_event_delivered: .*crtc=(\d+)', line):
            frames[m[1]] = frames.get(m[1], 0) + 1
        elif ' early: ' in line:
            found['all_messages'] += 1
    return found | {'frames': max(frames.values(), default=0)}


# linux#7636: display firmware messages are handled in batches, not with one high-priority worker run each.
# Plain main has one run per message, so there high_priority_runs is also the number of messages.
def display():
    facts = {}
    fixed = f' {EARLY}\t' in Path('/proc/kallsyms').read_text()
    kprobes = [f'p:rows/early appledrm:{EARLY} endpoint=%x1:u8'] if fixed else []
    events = ['workqueue/workqueue_queue_work', 'workqueue/workqueue_execute_start', 'drm/drm_vblank_event_delivered'] + \
        (['rows/early'] if fixed else [])
    with clip(5) as path:
        for name in ('before_sleep', 'after_sleep'):
            if name == 'after_sleep':
                if sh('systemctl', 'is-active', 'greetd').stdout.strip() == 'active':
                    break    # never suspend the desktop in a rehearsal
                success = Path('/sys/power/suspend_stats/success')
                slept = int(read(success))
                sh('rtcwake', '-d', 'rtc0', '-m', 'freeze', '-s', '10', timeout=60)
                facts['slept'] = int(read(success)) - slept
                time.sleep(3)
            with tracing(events, kprobes) as lines:
                irqs, start = interrupts('389c08000.mbox-recv'), time.monotonic()
                source = draw(path)
                facts[name] = {'source': source, 'seconds': round(time.monotonic() - start, 1),
                               'mailbox_irqs': interrupts('389c08000.mbox-recv') - irqs, **message_runs(lines())}
    dmesg = sh('dmesg').stdout
    facts['display_faults'] = len(re.findall(r'apple-dcp.*(?:crash|timed out|timeout|overflow)', dmesg, re.I))
    runs = [facts[n] for n in ('before_sleep', 'after_sleep') if n in facts]
    if any(r['source'] != 'desktop' and r['high_priority_runs'] + r['batch_runs'] < 100 for r in runs):
        raise RuntimeError(f'inconclusive: the screen was hardly updated: {facts}')
    return facts.get('slept') == 1 and not facts['display_faults'] and \
        all(0 < r['all_batch_runs'] < 0.8 * r['all_messages'] for r in runs), facts


def announce(trial):
    """Replace the login screen with a message, so nobody signs in or restarts during a trial. Best effort."""
    try:
        place = read(f'/var/lib/j414c-{trial}/queue').split()[-1].replace('/', ' of ')
        text = (f'TEST BOOT {place} IS RUNNING', '', 'Please leave the Mac alone. It restarts by itself.',
                'The login screen comes back when the whole batch is finished.')
        sh('systemctl', 'stop', 'greetd', timeout=10)
        sh('chvt', '1')
        with open('/dev/tty1', 'w') as tty:
            tty.write('\033[2J\033[8;1H' + ''.join(f'        {line}\r\n' for line in text))
    except Exception as e:    # a missing message must not cost the trial its result
        print(f'no message on screen: {type(e).__name__}: {e}', flush=True)


def main():
    if os.geteuid():
        sys.exit('needs root')
    if sys.argv[1:2] == ['--rehearse']:
        trial, probes = 'rehearsal', sys.argv[2:] or TRIALS['rwmain']
    else:
        trial = os.environ['TRIAL']
        probes = TRIALS[trial]
        announce(trial)
    record = {'trial': trial, 'kernel': os.uname().release, 'probes': {}}
    for name in probes:
        start = time.monotonic()
        try:
            effect, facts = globals()[name]()
            record['probes'][name] = {'completed': True, 'effect': bool(effect), **facts}
        except Exception as e:    # one broken probe must not hide the others
            record['probes'][name] = {'completed': False, 'effect': False, 'error': f'{type(e).__name__}: {e}'}
        record['probes'][name]['took_s'] = round(time.monotonic() - start, 1)
        print(name, json.dumps(record['probes'][name]), flush=True)
        if trial != 'rehearsal':
            Path('facts.json').write_text(json.dumps(record, indent=1) + '\n')
    record['failed_units'] = [s.split()[0] for s in sh('systemctl', '--failed', '--no-legend', '--plain').stdout.splitlines()]
    record['displays'] = sorted(p.parent.name for p in Path('/sys/class/drm').glob('card*-*/status') if read(p) == 'connected')
    if trial != 'rehearsal':
        Path('facts.json').write_text(json.dumps(record, indent=1) + '\n')
    print('failed units:', record['failed_units'], 'displays:', record['displays'])
    want = 'completed' if trial in CONTROLS or trial == 'rehearsal' else 'effect'
    return 0 if all(p[want] for p in record['probes'].values()) else 1


if __name__ == '__main__':
    sys.exit(main())
