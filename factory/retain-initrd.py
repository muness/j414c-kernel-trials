#!/usr/bin/python3 -I
"""retain-initrd.py <trial> build|verify <initrd>
Retain the qualified early userspace (built for dock04 on Dec 6, carried unchanged in the dock05
reference initrd in seed/ref). Replace only the contiguous newc module records with the ones a
fresh mkinitcpio run produced for the trial kernel."""
import hashlib
from pathlib import Path
import re
import subprocess as sp
import sys

factory = Path(__file__).resolve().parent
m2pm = factory.parent
assert len(sys.argv) == 4 and re.fullmatch(r'[a-z][a-z0-9]{5}', sys.argv[1]) and sys.argv[2] in ('build', 'verify')
trial = sys.argv[1]
root = m2pm/'trials'/trial
assert (root/'kernel').read_text().strip() == trial, 'only a kernel-owning trial has its own initrd'
prior = factory/'seed/ref/initrd.img'
fresh = root/'prep/assembly-inputs/mkinitcpio.img'
oldrel = b'7.3.0-j414c-dock05-5b79c388'
release = (root/'release').read_text().strip()
commit = (root/'source.commit').read_text().strip()
assert re.fullmatch(r'[0-9][0-9A-Za-z.+_-]*-j414c-' + trial + '-' + commit[:8], release), release
newrel = release.encode()
builtin = set((root/'stage/usr/lib/modules'/release/'modules.builtin').read_text().split())

def unpack(path):
    data = path.read_bytes()
    # Both pinned source layout and fresh builder: a 10 KiB early newc followed by one zstd frame.
    early = data[:10240]
    assert hashlib.sha256(early).hexdigest() == '64123b4039a9256717768585119f0e7365252020cf09211953527d8e7c61b987', 'early cpio differs'
    assert data[10240:10244] == b'\x28\xb5\x2f\xfd'
    main = sp.check_output(['zstd','-dq','-c'], input=memoryview(data)[10240:])
    records = []
    pos = 0
    while True:
        start = pos
        assert main[pos:pos+6] == b'070701'
        h = [int(main[pos+i:pos+i+8],16) for i in range(6,110,8)]
        pos += 110
        assert h[11] > 0 and main[pos+h[11]-1] == 0
        name = main[pos:pos+h[11]-1]
        pos = (pos+h[11]+3)&~3
        pos = (pos+h[6]+3)&~3
        assert pos <= len(main)
        if name == b'TRAILER!!!':
            assert not any(main[pos:]); break
        records.append((name, start, pos, h[0], h[4]))
    group = [r for r in records if r[0].startswith(b'usr/lib/modules/')]
    assert group and group[0][0] == b'usr/lib/modules/' and all(a[2] == b[1] for a,b in zip(group, group[1:]))
    # Newc inode identities must remain disjoint from retained records. No hardlink spans the splice.
    assert all(r[4] <= 1 for r in group) and len({r[3] for r in records}) == len(records)
    return early, memoryview(main), group, pos

def parts(path):
    early, main, group, end = unpack(path)
    a,b = group[0][1], group[-1][2]
    return early, main[:a], main[a:b], main[b:end], group

assert hashlib.sha256(prior.read_bytes()).hexdigest() == '8e1403a812943e5d27ed497283d4af6c3098f4010ae05bf1ddecff26a1aa3173'
old = parts(prior)
new = parts(fresh)
assert old[0] == new[0]
# The trial kernel may add modules (new hard dependencies). A module record the retained image had
# may only disappear when the trial kernel has that driver built in.
was = {r[0].replace(oldrel,newrel) for r in old[4]}; now = {r[0] for r in new[4]}
gone = sorted(n.decode() for n in was - now); added = sorted(n.decode() for n in now - was)
unexplained = [n for n in gone if n.endswith('.ko') and n.split('/', 4)[4] not in builtin]
assert not unexplained and all(n.endswith(('.ko', '/')) for n in gone), ('module records lost', gone)
# Allocate unique newc inode IDs for this module set. No hard links.
region=bytearray(new[2])
for i,record in enumerate(new[4]):
    start=record[1]-new[4][0][1]+6
    region[start:start+8]=f'{0x100000+i:08x}'.encode()
new=new[:2]+(region,)+new[3:]
assert all(r[0] == b'usr/lib/modules/' or r[0].startswith(b'usr/lib/modules/'+newrel+b'/') for r in new[4])
output = Path(sys.argv[3])
if sys.argv[2] == 'build':
    with output.open('xb') as f:
        f.write(old[0]); f.flush()
        with sp.Popen(['zstd','-T2','-q','-3','-c'],stdin=sp.PIPE,stdout=f) as proc:
            for buf in (old[1],new[2],old[3]): proc.stdin.write(buf)
            proc.stdin.write(bytes(-(len(old[1])+len(new[2])+len(old[3])) % 512)); proc.stdin.close()
            assert proc.wait() == 0
out = parts(output)
assert out[0] == old[0] and out[1] == old[1] and out[2] == new[2] and out[3] == old[3]
assert all(oldrel not in bytes(segment) for segment in out[:4])
print('CPIO: first 10240 bytes identical; main newc before/after module records byte-identical including metadata, content, links, order and trailer. No old release. All',len(out[4]),'module subtree records (including indexes) from fresh',trial,'with unique inode numbers. Retained omarchy-mac-boot 20261204-1 userspace.')
print('Module records added relative to the retained image:', added)
print('Module records dropped because the driver is built in:', gone)
