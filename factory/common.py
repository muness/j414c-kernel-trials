"""Shared paths, pins and helpers for the m2pm trial factory. No boot-volume I/O."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

FACTORY = Path(__file__).resolve().parent
M2PM = FACTORY.parent
BASE = M2PM.parent
TRIALS = M2PM / 'trials'
# Loaders registered by factory/loader/register: loaders/<name>/{aura.bin,pins.json}. A trial boots
# one only when trials/<trial>/loader names it; every other trial boots the qualified AURA below.
LOADERS = M2PM / 'loaders'

NAME = re.compile(r'[a-z][a-z0-9]{5}')
DTB_NAME = 't6021-j414c.dtb'
DOCK = '7.3.0-j414c-dock05-5b79c388'
FALLBACK = '7.3.0-7-1-ARCH'
# The dock05 build (Dec 6) seeds every trial: its config, its device tree as the qualification
# reference, and its appledrm.ko for the signing-key check. Copies of those files live in seed/.
SEED = FACTORY / 'seed'
DOCK_DTB = SEED / 'dock05-t6021-j414c.dtb'
DOCK_DTB_SHA = '066f12052b1bafee65b8e9497254655de01b4a7cfa313299201fe7223875c2f2'
DOCK_CONFIG = SEED / 'dock05.config'
DOCK_APPLEDRM = SEED / 'dock05-appledrm.ko'

# Loader inputs, pinned exactly as ave5676/loader/{compose,check-build,verify-pair} pinned them.
AURA = BASE / 'tested/aura/build/aura.bin'
AURA_SHA = '67ed43b0e8bc28828d1614ffe36b1a6a3536ec4943d48c89506a14966b150b2f'
COMPOSER = BASE / 'tested/aura/tools/compose_stage2.py'
COMPOSER_SHA = '0694e117440ba83d0b6abe4315a2aa9b4c5d0e1877088ccfa9bdf0e0c5dc0220'
SELECTOR = BASE / 'desktop-loader/j414c-selector.bin'
SELECTOR_SHA = '7b072c84deae6df4b750ea220977aeb87c1325a3acd3320768070adafb571bbe'
UBOOT_SRC = BASE / 'desktop-loader/u-boot'
UBOOT_REV = '84382f65f6725263f1bdb3c9594607cef610e0a7'
# The dock04 U-Boot inputs (Dec 6), kept in seed/: every trial's loader is these bytes with only
# the three filename tokens changed.
PREDECESSOR = SEED / 'loader-dock04'
PREDECESSOR_PINS = {
    'bootcmd': '0fc5cec552c195f6d13f7aba1a859a19b6bacc031c0deb8b539956d95805cf79',
    'uboot-build/.config': '184843e73b7abb0ccaabec756dfd7975548b4b130d6b77d0e19c6399f8e69a9e',
    'uboot-build/u-boot-nodtb.bin': 'ac14a1e7286e41621e0bf4a84df0f5528931f2d634e12d2a18ddd869350ba2d2',
}
TOKEN = b'j414c-dock04.'
AURA_BASE = '2cf23900914a36d3f702e3c45540276f77d904d8'
AURA_SMP_BLOB = '284c1006a9a514b806a305398bcc8ac267840228'
# The reference image every trial's UKI is compared with: dock05's, with its command line section
# (the bytes pinned by CMD_SHA), its initrd and the list of that initrd's files.
REF_UKI = SEED / 'ref'
REF_CMDLINE = REF_UKI / 'cmdline'
CMD_SHA = '3e2ce9890526752d57c2720f00df28ad283d5baca8ddad5542cdd077afcd0cf4'
ESP_PARTUUID = '78c96ef4-9e41-493b-b093-d624abbfb1fc'
BOOT_PARTUUID = '6a216143-dd77-45e6-86e8-a0444b64ace2'
STAGE_MIN_FREE = 30 * 1024 * 1024
MARKER_SCRATCH = 8192
DCPS = (0x389c00000, 0x289c00000, 0x315c00000, 0x48dc00000, 0x50dc00000)
ENV = {**os.environ, 'LC_ALL': 'C'}


def require(ok, reason):
    if not ok:
        raise SystemExit('STOP: ' + reason)


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cmdline_section(path):
    """The .cmdline section mkinitcpio --cmdline makes from a one-line file:
    printf '%s\\n\\0' "$(grep -ha '^[^#]' file | tr -s '\\n' ' ')"."""
    data = Path(path).read_bytes()
    require(data.endswith(b'\n') and data.count(b'\n') == 1 and not data.startswith(b'#') and
            all(0x20 <= c < 0x7f for c in data[:-1]) and data[:-1].split(), f'{path}: not one printable line')
    return data[:-1] + b' \n\0'


def luks_only_change(ref, args, extra=()):
    """args (a list of arguments) differs from ref only in rd.luks.* arguments and in the extra
    arguments named (a trial's cmdline.extra): every other argument is identical and in the same
    order."""
    def keep(a):
        return [x for x in a if not x.startswith(b'rd.luks.') and x not in extra]
    return keep(ref) == keep(args)


def run(*args, **kw):
    return subprocess.check_output([str(a) for a in args], text=True, env=ENV, **kw).strip()


def tree_hash(root):
    """LC_ALL=C find . -type f -print0 | sort -z | xargs -0r sha256sum -z | sha256sum, refusing
    anything but directories and regular files (the receipt's module_tree_sha256)."""
    return subprocess.check_output(['/usr/bin/bash', '-euo', 'pipefail', '-c',
        '[[ -z $(find . ! -type d ! -type f -print -quit) ]]; find . -type f -print0 | sort -z | xargs -0r sha256sum -z -- | sha256sum'],
        cwd=root, text=True, env=ENV).split()[0]


def elf_notes(elf, section):
    data = subprocess.check_output(['objcopy', '-O', 'binary', '-j', section, str(elf), '/dev/stdout'])
    ids = re.findall(r'^\s*Build ID: ([0-9a-f]{40})$', run('readelf', '-n', elf), re.M)
    require(len(ids) == 1 and bytes.fromhex(ids[0]) in data, 'missing unique GNU build ID: ' + str(elf))
    return data


class Trial:
    """One trial's build outputs, per the layout contract: kernel artifacts only from
    trials/<kernel>/{out,stage}, the device tree from trials/<trial>/out."""

    def __init__(self, name):
        require(NAME.fullmatch(name) is not None, 'trial names are exactly six characters, ^[a-z][a-z0-9]{5}$')
        self.name = name
        self.dir = TRIALS / name
        self.kernel = (self.dir / 'kernel').read_text().strip()
        require(NAME.fullmatch(self.kernel) is not None, 'bad kernel trial name')
        self.kdir = TRIALS / self.kernel
        self.dt_only = self.kernel != name
        self.commit = (self.dir / 'source.commit').read_text().strip()
        self.kcommit = (self.kdir / 'source.commit').read_text().strip()
        require(re.fullmatch(r'[0-9a-f]{40}', self.commit) and re.fullmatch(r'[0-9a-f]{40}', self.kcommit), 'source.commit')
        # A variant shares its kernel trial's commit, so also its device tree: only what is around
        # the kernel differs (loader, stay, test, limit).
        self.variant = self.dt_only and self.commit == self.kcommit
        self.release = (self.dir / 'release').read_text().strip()
        require((self.kdir / 'release').read_text().strip() == self.release, 'release differs from the kernel trial')
        require((self.kdir / 'kernel').read_text().strip() == self.kernel, 'kernel trial does not own its kernel')
        require(re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(-rc[0-9]+)?-j414c-' + self.kernel + '-' + self.kcommit[:8], self.release) is not None,
                'release is not <kver>-j414c-<kernel>-<sha8>: ' + self.release)
        self.out = self.kdir / 'out'
        self.image = self.out / 'Image'
        self.vmlinux = self.out / 'vmlinux'
        self.modules = self.kdir / 'stage/usr/lib/modules' / self.release
        self.dtb = self.dir / 'out' / DTB_NAME
        self.prep = self.dir / 'prep'
        self.kprep = self.kdir / 'prep'
        self.bundle = self.dir / 'bundle'
        self.stage_path = f'm1n1/j414c-{name}.bin'
        self.efi = f'j414c-{name}.efi'
        self.kefi = f'j414c-{self.kernel}.efi'
        # Optional trials/<kernel trial>/cmdline: the UKI command line instead of the reference.
        own = self.kdir / 'cmdline'
        self.cmdline = own if own.exists() else None
        self.cmdline_sha = digest(cmdline_section(own)) if self.cmdline else CMD_SHA
        # Optional trials/<kernel trial>/cmdline.extra: the arguments that command line adds for
        # this trial only (one boot with kvm-arm.mode=nested, say), one per line.
        extra = self.kdir / 'cmdline.extra'
        self.cmdline_extra = set(extra.read_bytes().split()) if extra.exists() else set()
        # Optional trials/<trial>/loader: a loader trial. Its Stage 2 carries the registered Aura
        # it names instead of the qualified one, pinned by that loader's own record.
        own = self.dir / 'loader'
        if own.exists():
            self.loader = own.read_text().strip()
            require(NAME.fullmatch(self.loader) is not None, 'bad loader name')
            # A loader that misbehaved on hardware stays on record but is never composed again.
            require(not (LOADERS / self.loader / 'DO-NOT-USE').exists(), f'loader {self.loader} is withdrawn: see loaders/{self.loader}/DO-NOT-USE')
            pins = json.loads((LOADERS / self.loader / 'pins.json').read_text())
            require(pins['name'] == self.loader and all(re.fullmatch(r'[0-9a-f]{64}', pins[k]) for k in ('sha256',)) and
                    all(re.fullmatch(r'[0-9a-f]{40}', pins[k]) for k in ('base', 'smp_blob')), 'malformed loader record')
            self.aura = LOADERS / self.loader / 'aura.bin'
            self.aura_sha, self.aura_base, self.aura_smp_blob = pins['sha256'], pins['base'], pins['smp_blob']
        else:
            self.loader = None
            self.aura, self.aura_sha, self.aura_base, self.aura_smp_blob = AURA, AURA_SHA, AURA_BASE, AURA_SMP_BLOB
        # Optional trials/<trial>/uboot: a U-Boot trial. Its Stage 2 carries the registered U-Boot
        # it names (factory/loader/register-uboot) instead of the dock04 build.
        own = self.dir / 'uboot'
        if own.exists():
            self.uboot = own.read_text().strip()
            require(NAME.fullmatch(self.uboot) is not None, 'bad U-Boot name')
            self.uboot_dir = M2PM / 'uboots' / self.uboot
            pins = json.loads((self.uboot_dir / 'pins.json').read_text())
            require(pins['name'] == self.uboot and re.fullmatch(r'[0-9a-f]{40}', pins['rev']) and
                    pins['files'].keys() == PREDECESSOR_PINS.keys(), 'malformed U-Boot record')
            self.uboot_pins, self.uboot_rev, self.uboot_env = pins['files'], pins['rev'], b'preboot='
            # U-Boot overwrites these answers in place, so both values of each have the same length.
            self.uboot_vars = 'chosen.aurora,kbd-test=none\nchosen.aurora,kbd-dev=no\n'
        else:
            self.uboot = None
            self.uboot_dir, self.uboot_pins, self.uboot_rev = PREDECESSOR, PREDECESSOR_PINS, UBOOT_REV
            self.uboot_env, self.uboot_vars = b'bootcmd=', ''

    def source(self):
        return Path((M2PM / 'source').read_text().strip()).resolve(strict=True)

    def tree(self, commit):
        return run('git', '-C', self.source(), 'rev-parse', commit + '^{tree}')

    def kernel_receipt(self):
        return json.loads((self.kdir / 'bundle/lib/receipt.json').read_text())


def obj_view(t, where):
    """A read-only stand-in for the build's object tree, assembled from copied-out files, for
    ~/src/muness/my-laptop-setup/recovery/kernel-camera (it reads .config, Image, the signing
    certificate, Module.symvers, appledrm.ko and include/config/kernel.release)."""
    where.mkdir()
    links = {'.config': t.out / 'config', 'arch/arm64/boot/Image': t.image,
             'certs/signing_key.x509': t.out / 'signing_key.x509', 'Module.symvers': t.out / 'Module.symvers',
             'drivers/gpu/drm/apple/appledrm.ko': t.modules / 'kernel/drivers/gpu/drm/apple/appledrm.ko'}
    for name, target in links.items():
        require(target.is_file(), f'build output missing: {target}')
        (where / name).parent.mkdir(parents=True, exist_ok=True)
        (where / name).symlink_to(target)
    (where / 'include/config').mkdir(parents=True)
    (where / 'include/config/kernel.release').write_text(t.release + '\n')
    return where


def camera_admit(t, scratch):
    """Isolated QEMU add/delete of the staged v4l2loopback against the target Image, as
    ave5676/loader/admit-camera did."""
    view = obj_view(t, scratch / 'obj')
    loader = FACTORY / 'loader/admit-camera'
    subprocess.run([loader, view, t.modules.parent.parent.parent, t.release], check=True,
                   env={**ENV, 'QEMU_SYSTEM_AARCH64': str(loader)})
