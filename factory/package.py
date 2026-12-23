#!/usr/bin/python3 -I
"""package.py <trial>: assemble trials/<trial>/bundle from the verified pair and the rendered
boot-time files, then generate trials/<trial>/{deploy,authorize,retire}. Generalizes ave5676/package.
package.py --scripts <trial>: regenerate only deploy, authorize and retire from the existing,
verified bundle (the bundle and its manifest pin do not change)."""
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE))
from common import M2PM, Trial, require, sha, digest, elf_notes

scripts_only = len(sys.argv) == 3 and sys.argv[1] == '--scripts'
require((len(sys.argv) == 2 or scripts_only) and os.geteuid() != 0, 'usage: package.py [--scripts] <trial>, unprivileged')
os.umask(0o077)
t = Trial(sys.argv[-1])


def generate_scripts():
    """The generated root scripts (never run by the factory), from the bundle as it is."""
    subprocess.run(['sha256sum', '--strict', '--check', '--status', 'SHA256SUMS'], cwd=t.bundle, check=True)
    r = json.loads((t.bundle / 'lib/receipt.json').read_text())
    require(r['trial'] == t.name and r['kernel_release'] == t.release, 'receipt is for another trial')
    names = [line.split('  ', 1)[1] for line in (t.bundle / 'SHA256SUMS').read_text().splitlines()]
    fields = {'TRIAL': t.name, 'REL': t.release, 'BUNDLE': str(t.bundle), 'TRIALDIR': str(t.dir), 'GROUP': 'muness',
              'STAGE_SHA': r['sha256'], 'UKI_SHA': r['uki_sha256'], 'TREE_SHA': r['module_tree_sha256'],
              'LIBSUMS': ''.join(f'{sha(t.bundle / n)}  ./{n[4:]}\n' for n in names if n.startswith('lib/')).rstrip('\n'),
              'KEEPCONF': (HERE / 'templates/modules-keep.conf').read_text().rstrip('\n'),
              'SETTLED': (HERE / 'templates/settled.sh').read_text().rstrip('\n')}
    for name in ('deploy', 'authorize', 'retire'):
        text = (HERE / 'templates' / name).read_text()
        for key, value in fields.items():
            text = text.replace(f'@{key}@', value)
        require(not re.search(r'@[A-Z_]+@', text), 'unrendered field in ' + name)
        target = t.dir / name
        target.write_text(text)
        target.chmod(0o755 if name == 'authorize' else 0o644)
    print(f'{t.bundle.relative_to(M2PM)}:')
    print((t.bundle / 'SHA256SUMS').read_text(), end='')
    print('manifest pin', sha(t.bundle / 'SHA256SUMS'))


if scripts_only:
    generate_scripts()
    sys.exit(0)
require(not t.bundle.exists(), f'{t.bundle} exists; not overwriting it')
pair = t.prep / 'pair'
r = json.loads((pair / 'receipt.json').read_text())
require(r['trial'] == t.name and r['kernel_release'] == t.release, 'receipt is for another trial')
work = t.dir / '.bundle.tmp'
shutil.rmtree(work, ignore_errors=True)
lib = work / 'lib'
shutil.copytree(t.prep / 'lib', lib)
shutil.copyfile(pair / 'receipt.json', lib / 'receipt.json')
lib.joinpath('kernel.notes').write_bytes(elf_notes(t.vmlinux, '.notes'))
lib.joinpath('appledrm.notes').write_bytes(elf_notes(t.modules / 'kernel/drivers/gpu/drm/apple/appledrm.ko', '.note.gnu.build-id'))
require(len((lib / 'appledrm.notes').read_bytes()) == 36, 'appledrm build note')
require(digest((lib / 'kernel.notes').read_bytes()) == r['kernel_notes_sha256'] and
        digest((lib / 'appledrm.notes').read_bytes()) == r['appledrm_build_note_sha256'], 'runtime notes differ from the receipt')
(lib / 'uki.prop').write_bytes(r['uki_sha256'].encode() + b'\0')
for i, h in enumerate([r['sha256'], r['parts'][1]['sha256'], r['parts'][2]['raw_sha256']]):
    (lib / f'measurement-{i}').write_bytes(bytes.fromhex(h))
# Checked at boot from inside the installed module directory, before the test.
runtime = ['vmlinuz', 'config', 'modules.dep', 'kernel/drivers/gpu/drm/apple/appledrm.ko', 'updates/v4l2loopback.ko']
(lib / 'runtime.sha256').write_text(''.join(f'{sha(t.modules / p)}  ./{p}\n' for p in runtime))
shutil.copyfile(pair / Path(t.stage_path).name, work / Path(t.stage_path).name)
shutil.copyfile(t.prep / 'uki' / t.efi, work / t.efi)
require(sha(work / t.efi) == r['uki_sha256'] and sha(work / Path(t.stage_path).name) == r['sha256'], 'bundle bytes differ from the receipt')
subprocess.run(['tar', '--sort=name', '--owner=0', '--group=0', '--numeric-owner', '-C', t.modules.parent,
                '-cf', work / 'modules.tar', t.release], check=True)
names = sorted(f'lib/{p.name}' for p in lib.iterdir()) + [Path(t.stage_path).name, t.efi, 'modules.tar']
(work / 'SHA256SUMS').write_text(''.join(f'{sha(work / n)}  {n}\n' for n in names))
for p in work.rglob('*'):
    p.chmod(0o755 if p.is_dir() else 0o644)
work.chmod(0o755)
work.rename(t.bundle)

generate_scripts()
