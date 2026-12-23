#!/usr/bin/python3 -I
"""qualify.py <trial>: offline qualification of a kernel-owning trial's kernel, module tree and
initrd/UKI (generalizes ave5676/qualify.py and finish-production). No installs. Writes
trials/<trial>/prep/{driver-digests,runtime.sha256,SHA256SUMS}."""
import filecmp
import hashlib
import mmap
import os
from pathlib import Path
import struct
import subprocess as sp
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (M2PM, DOCK, DOCK_CONFIG, DOCK_APPLEDRM, REF_UKI, REF_CMDLINE, FACTORY, DTB_NAME, Trial, require,
                    sha, camera_admit, cmdline_section, luks_only_change)

assert len(sys.argv) == 2 and os.geteuid() != 0
t = Trial(sys.argv[1])
require(not t.dt_only, f'{t.name} shares the kernel of {t.kernel}; qualify that trial')
root = t.dir
release = t.release
stage = t.kdir / 'stage/usr'
modules = t.modules
prep = t.prep
uki = prep / 'uki'
candidate = uki / t.efi
image = modules / 'vmlinuz'
dtb = modules / 'dtbs' / DTB_NAME
ko_path = Path('kernel/drivers/gpu/drm/apple/appledrm.ko')
ko = modules / ko_path
cert = t.out / 'signing_key.x509'


def run(*cmd, **kw):
    return sp.run([str(c) for c in cmd], check=True, **kw)


def text(*cmd):
    return sp.check_output([str(c) for c in cmd], text=True).strip()


def same(a, b):
    assert filecmp.cmp(a, b, shallow=False), (a, b)


def members(d):
    return {p.relative_to(d) for p in d.rglob('*.ko')}


def embedded(p, cert_bytes):
    with p.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
        assert m.find(cert_bytes) >= 0, f'Build certificate missing from {p}'


def check_module_signature(tmp, path):
    mod = path.read_bytes(); marker = b'~Module signature appended~\n'; assert mod.endswith(marker)
    end = len(mod) - len(marker) - 12
    algo, algo_hash, typ, signer_len, key_len, length = struct.unpack_from('>5B3xI', mod, end)
    assert (algo, algo_hash, typ, signer_len, key_len) == (0, 0, 2, 0, 0) and 0 < length < end
    offset = end - length
    (tmp / 'signed-content').write_bytes(mod[:offset]); signature = mod[offset:end]
    run('openssl', 'cms', '-verify', '-verify_retcode', '-binary', '-inform', 'DER', '-nointern', '-noverify',
        '-certfile', tmp / 'public.pem', '-content', tmp / 'signed-content', '-out', os.devnull, input=signature)


# Source and configuration. The shared source checkout moves between trials; look objects up by commit.
require(t.tree(t.commit), 'commit unknown to the source checkout')
cfg = DOCK_CONFIG.read_bytes().replace(b'-j414c-dock05-5b79c388', f'-j414c-{t.name}-{t.commit[:8]}'.encode())
assert cfg == (root / 'config.input').read_bytes(), 'config seed is not the dock05 configuration with this release'
diff = text(t.source() / 'scripts/diffconfig', root / 'config.input', t.out / 'config')
assert diff == (root / 'config.semantic-diff').read_text().strip(), 'recorded semantic config diff is stale'
print('Configuration changes against the dock05 seed:', diff.splitlines())
run('sha256sum', '--check', '--status', FACTORY / 'firmware-speaker.sha256')
assert text('systemctl', 'is-active', 'speakersafetyd.service') == 'active'
assert text('systemctl', 'is-enabled', 'speakersafetyd.service') == 'enabled'
print('Verified commit, config seed, speaker policy and firmware.')
same(modules / 'config', t.out / 'config'); same(image, t.image); same(dtb, t.out / DTB_NAME)
assert 'apple,j414c' in text('fdtget', dtb, '/', 'compatible').split()
node = '/soc/sleep-controller@28e080000'
assert text('fdtget', dtb, node, 'status') == 'okay'
assert text('fdtget', '-tx', dtb, node, 'apple,sleep-tested') == ''
assert Path('/proc/device-tree/chosen/asahi,os-fw-version').read_bytes() == b'13.5\0'
print('Board sleep controller enabled and sleep-tested at OS firmware 13.5.')

# Module tree
assert not (modules / 'build').exists() and not (modules / 'source').exists()
assert all(not p.is_symlink() and (p.is_dir() or p.is_file()) for p in modules.rglob('*')), 'Unexpected module tree file type'
with image.open('rb') as fp:
    h = fp.read(64); assert h[:2] == b'MZ' and h[56:60] == b'ARM\x64'
    fp.seek(struct.unpack_from('<I', h, 60)[0]); assert fp.read(6) == b'PE\0\0\x64\xaa'
camera = Path('updates/v4l2loopback.ko')
with tempfile.TemporaryDirectory(prefix='.camera.', dir=prep) as td:
    camera_admit(t, Path(td))
files = sorted(members(modules)); assert files
assert set(files) == {camera} | {Path(m) for m in (modules / 'modules.order').read_text().splitlines()}
depcheck = run('depmod', '-en', '-F', t.out / 'System.map', '-b', stage, release, stdout=sp.DEVNULL, stderr=sp.PIPE)
assert not depcheck.stderr, depcheck.stderr.decode()
ver = f'{release} SMP preempt mod_unload aarch64'
key = text('modinfo', '-F', 'sig_key', ko)
assert key and key != text('modinfo', '-F', 'sig_key', DOCK_APPLEDRM), 'signing key reused from dock05'
assert 'Build ID: ' in text('readelf', '-n', t.vmlinux) and 'Build ID: ' in text('readelf', '-n', ko)
for i in range(0, len(files), 128):
    batch = [modules / m for m in files[i:i+128]]
    for field, expected in [('vermagic', ver), ('sig_id', 'PKCS#7'), ('sig_key', key), ('sig_hashalgo', 'sha512')]:
        values = sp.check_output(['modinfo', '-F', field, *batch], text=True).splitlines()
        assert len(values) == len(batch) and all(v.strip() == expected for v in values), field
for mod in ['nvme_apple', 'apple_sart', 'dm_crypt', 'btrfs', 'dockchannel_hid', 'usbhid', 'aurora', 'appledrm', 'brcmfmac',
            'brcmfmac_wcc', 'snd_soc_macaudio', 'snd_soc_apple_mca', 'snd_soc_tas2764', 'ipheth', 'zram', 'v4l2loopback']:
    run('modprobe', '--show-depends', '-C', os.devnull, '-d', stage, '-S', release, mod, stdout=sp.DEVNULL)
sects = text('readelf', '-SW', ko); assert ' .BTF ' in sects and ' .debug_info ' not in sects
embedded(image, cert.read_bytes())
print(len(files), 'matching staged, SHA-512 signed modules, no unresolved symbols; appledrm BTF retained, DWARF stripped.')
print('appledrm', text('modinfo', '-F', 'signer', ko), key, text('readelf', '-n', ko).split('Build ID: ')[1].split()[0])
print('trusted certificate sha256', sha(cert))
with (prep / 'driver-digests').open('w') as f:
    for driver in ['apple_aes', 'apple_dpxbar', 'appledrm', 'brcmfmac', 'brcmfmac_wcc', 'zram', 'aurora', 'dockchannel_hid',
                   'usbhid', 'nvme_apple', 'dm_crypt', 'btrfs', 'snd_soc_macaudio', 'snd_soc_apple_mca', 'snd_soc_cs42l84',
                   'snd_soc_tas2764', 'v4l2loopback']:
        r = sp.run(['modinfo', '-b', str(stage), '-k', release, '-n', driver], text=True, capture_output=True)
        if r.returncode == 0 and r.stdout.strip().startswith('/'):
            p = Path(r.stdout.strip()); f.write(f'{sha(p)}  {p.relative_to(M2PM)}\n')
        else:
            f.write(f'{"builtin-or-absent":64}  {driver}\n')

with tempfile.TemporaryDirectory(prefix='.qualification.', dir=prep) as td:
    tmp = Path(td); run('openssl', 'x509', '-inform', 'DER', '-in', cert, '-out', tmp / 'public.pem'); check_module_signature(tmp, ko)

    def extract(pe, names, where):
        where.mkdir()
        run('objcopy', *(a for n in names for a in ('--dump-section', f'.{n}={where/n}')), pe, where / 'discard.efi')
        (where / 'discard.efi').unlink()
    sections = text('objdump', '-h', candidate); assert 'file format pei-aarch64-little' in sections and '.dtb' not in sections
    new = tmp / 'new'; old = tmp / 'old'
    extract(candidate, ['linux', 'initrd', 'uname', 'cmdline', 'osrel'], new)
    extract(REF_UKI / 'j414c-dock05.efi', ['cmdline', 'osrel'], old)
    same(new / 'linux', image); same(new / 'initrd', uki / 'initrd.img')
    if t.cmdline:
        assert (new / 'cmdline').read_bytes() == cmdline_section(t.cmdline), 'UKI command line is not trials/<t>/cmdline'
    else:
        same(new / 'cmdline', old / 'cmdline')
    run(FACTORY / 'retain-initrd.py', t.name, 'verify', new / 'initrd')

    def pe_layout(path):
        with path.open('rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as pe:
            p, = struct.unpack_from('<I', pe, 60)
            count, = struct.unpack_from('<H', pe, p+6); optlen, = struct.unpack_from('<H', pe, p+20)
            opt = p+24; align, = struct.unpack_from('<I', pe, opt+32); image_size, = struct.unpack_from('<I', pe, opt+56)
            found = []; end = 0
            for i in range(count):
                s = opt+optlen+40*i; name = pe[s:s+8].rstrip(b'\0')
                size, rva, rawsz, offset = struct.unpack_from('<4I', pe, s+8)
                assert end <= rva and rva % align == 0 and offset + rawsz <= len(pe)
                end = rva + max(size, rawsz)
                if name == b'.initrd':
                    assert i == count-1 and size <= rawsz
                    found.append((name, rva, pe[s+36:s+40]))
                else:
                    found.append((pe[s:s+40], hashlib.sha256(memoryview(pe)[offset:offset+rawsz]).digest()))
            assert image_size == ((end+align-1)//align)*align
            return found
    assert pe_layout(candidate) == pe_layout(prep / 'assembly-inputs/mkinitcpio.efi')
    assert (new / 'uname').read_bytes().rstrip(b'\0') == release.encode()
    old_version = b'VERSION_ID=' + DOCK.encode() + b'\n'
    current_version = b'VERSION_ID=' + release.encode() + b'\n'
    old_osrel = (old / 'osrel').read_bytes(); assert old_osrel.startswith(old_version)
    assert (new / 'osrel').read_bytes() == current_version + old_osrel[len(old_version):]
    args = (new / 'cmdline').read_bytes().rstrip(b'\0').split(); ref_args = REF_CMDLINE.read_bytes().split()
    if t.cmdline:
        # A per-trial command line may add, remove or change rd.luks.* arguments, and add the
        # arguments its cmdline.extra names. Nothing else.
        extra = t.cmdline_extra
        assert extra <= set(args), 'cmdline.extra names an argument the command line lacks'
        assert args == t.cmdline.read_bytes().split() and luks_only_change(ref_args, args, extra), \
            'cmdline differs from the reference outside rd.luks.* and cmdline.extra'
        print('Command line: trials/' + t.kernel + '/cmdline; rd.luks.* arguments', [a.decode() for a in args if a.startswith(b'rd.luks.')],
              'instead of the reference', [a.decode() for a in ref_args if a.startswith(b'rd.luks.')],
              '; added for this trial', sorted(a.decode() for a in extra))

        def match(a, b):
            return luks_only_change(a, b, extra)
    else:
        assert args == ref_args
        match = list.__eq__
    assert b'nvme_apple.flush_interval=0' in args and b'user4k=on' in args and not any(b'sleep' in x for x in args)
    live_args = Path('/proc/cmdline').read_bytes().split()
    # Keep the exact qualified trial command line (rd.luks.* aside, with trials/<t>/cmdline). Stock RC omits its NVMe setting.
    assert match(args, live_args) or (text('uname', '-r') == '7.3.0-7-1-ARCH' and match(args, live_args + [b'nvme_apple.flush_interval=0']))
    for path, rd in [(old, REF_UKI / 'initrd.img'), (new, new / 'initrd')]:
        (path / 'fs').mkdir(); run('lsinitcpio', '-x', rd, cwd=path / 'fs', stdout=sp.DEVNULL)
    oldfs = old / 'fs'; newfs = new / 'fs'; mr = newfs / 'usr/lib/modules'; assert sorted(mr.iterdir()) == [mr / release]
    newmods = members(mr / release); oldmods = members(oldfs / 'usr/lib/modules' / DOCK); assert ko_path in newmods
    builtin = {Path(p) for p in (modules / 'modules.builtin').read_text().split()}
    # No reference driver may disappear unless this kernel has it built in. The keyboard hook
    # adds the Elecom 056e:011c USB HID (conf.d/99-trial-keyboard.conf).
    lost = oldmods - newmods - builtin
    assert not lost, ('reference initrd drivers missing', sorted(map(str, lost)))
    print('Initrd modules added relative to the dock05 reference:', sorted(map(str, newmods - oldmods)))
    print('Reference initrd modules now built in:', sorted(map(str, (oldmods - newmods) & builtin)))
    assert Path('kernel/drivers/gpu/drm/asahi/aurora.ko') in newmods
    names = {p.stem.replace('-', '_') for p in newmods}
    assert {'dockchannel_hid', 'usbhid', 'nvme_apple', 'dm_crypt', 'btrfs', 'aurora', 'appledrm', 'hid_elecom'} <= names
    assert not names.intersection({'brcmfmac', 'brcmfmac_wcc', 'snd_soc_macaudio', 'snd_soc_tas2764'})
    same(newfs / 'usr/lib/firmware/apple/tpmtfw-j414c.bin', Path('/usr/lib/firmware/vendor/apple/tpmtfw-j414c.bin'))
    for f in newmods:
        same(mr / release / f, modules / f)
    depmap = {Path(p): set(map(Path, deps.split())) for p, deps in
              (line.split(':', 1) for line in (modules / 'modules.dep').read_text().splitlines())}
    for f in newmods:
        assert depmap[f] <= newmods, (f, depmap[f] - newmods)
    for driver in ['dockchannel_hid', 'usbhid', 'nvme_apple', 'dm_crypt', 'btrfs', 'aurora', 'appledrm']:
        resolution = text('modprobe', '--show-depends', '-C', os.devnull, '-d', newfs / 'usr', '-S', release, driver)
        assert resolution and all(line.startswith('builtin ') or line.startswith('insmod ') and
                                  Path(line.split()[1]).relative_to(mr / release) in newmods
                                  for line in resolution.splitlines()), (driver, resolution)
    print('All initrd modules contain their complete staged hard-dependency closures; early keyboard, NVMe, dm-crypt, Btrfs and GPU resolve using embedded indices.')

    def assets(f):
        return {p.relative_to(f): (('link', os.readlink(p)) if p.is_symlink() else ('file', p.stat().st_mode & 0o777, sha(p)))
                for p in f.rglob('*') if (p.is_file() or p.is_symlink()) and not p.is_relative_to(f / 'usr/lib/modules')}
    a = assets(oldfs); b = assets(newfs)
    diffs = sorted(str(k) for k in a.keys() | b.keys() if a.get(k) != b.get(k))
    print('Initrd non-module file/link differences:', diffs, flush=True)
    # The reference initrd carries the retained userspace, so nothing outside the module tree may
    # differ. That userspace includes the host's four shutdown-only text console overrides, which
    # the live Plymouth hook packaged.
    assert not diffs, diffs
    for verb in ('halt', 'kexec', 'poweroff', 'reboot'):
        d = Path(f'etc/systemd/system/plymouth-{verb}.service.d/50-text-console.conf')
        assert b[d] == ('file', 0o644, 'fef3c4fbbfa7cac6be6809c213f3b5aaf62483f63c7770168fed57adf59e2876'), d
    mods = (newfs / 'etc/modules-load.d/MODULES.conf').read_text().splitlines(); assert 'appledrm' not in mods
    devices = [p for p in Path('/sys/bus/platform/devices').glob('*display-subsystem')
               if (p / 'of_node/compatible').read_bytes().split(b'\0')[0] == b'apple,display-subsystem']
    [display] = devices
    alias = (display / 'modalias').read_text().strip()
    radio = Path('/sys/bus/pci/devices/0000:01:00.0')
    assert (radio / 'driver').resolve(strict=True).name == 'brcmfmac'
    assert 'brcmfmac' in text('modprobe', '-R', '-C', os.devnull, '-d', stage, '-S', release, (radio / 'modalias').read_text().strip()).splitlines()
    assert 'appledrm' in text('modprobe', '-R', '-C', os.devnull, '-d', newfs / 'usr', '-S', release, alias).splitlines()
    assert 'RUN{builtin}+="kmod load"' in (newfs / 'usr/lib/udev/rules.d/80-drivers.rules').read_text()
    # No modprobe invocation here ever loads a module.
    print(len(newmods), 'initrd modules equal staged bytes; hardware alias', alias, 'resolves to appledrm. No force-load or firmware ordering change.')

runtime = sorted(p for p in modules.rglob('*') if p.is_file())
(prep / 'runtime.sha256').write_text(''.join(f'{sha(p)}  {p.relative_to(M2PM)}\n' for p in runtime))
paths = [image, modules / 'config', dtb, ko, modules / camera, cert, t.vmlinux, t.out / 'System.map', uki / 'initrd.img', candidate,
         prep / 'runtime.sha256', prep / 'driver-digests', root / 'source.commit', root / 'config.input', root / 'config.semantic-diff',
         FACTORY / 'firmware-speaker.sha256'] + ([t.cmdline] if t.cmdline else [])
manifest = ''.join(f'{sha(p)}  {p.relative_to(M2PM)}\n' for p in paths)
(prep / 'SHA256SUMS.tmp').write_text(manifest)
(prep / 'SHA256SUMS.tmp').replace(prep / 'SHA256SUMS')
print(manifest, end=''); print('UKI bytes:', candidate.stat().st_size)
print('Qualified against dock05 seed', DOCK)
