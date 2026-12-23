#!/usr/bin/python3 -I
"""qualify-dtb.py <dock05.dtb> <trial.dtb> [<base.dtb>]
Validate compiled phandle relationships against the DTB the running dock05 kernel was measured with,
not the source labels or numeric handles. A power trial may change PMGR domain flags; it may not
change /chosen, the sleep controller or how the five DCPs reach their display power.
With a base DTB (device-tree-only trials), also list every node and property that differs from it."""
from pathlib import Path
import sys
import libfdt

assert len(sys.argv) in (3, 4)
old, new = (libfdt.Fdt(Path(name).read_bytes()) for name in sys.argv[1:3])
sleep = '/soc/sleep-controller@28e080000'
south = '/soc/display-power@28e680000'
pmgr = '/soc/power-management@28e680000'
addresses = ('389c00000', '289c00000', '315c00000', '48dc00000', '50dc00000')

def props(dt, path):
    node = dt.path_offset(path)
    off = dt.first_property_offset(node, [libfdt.NOTFOUND])
    found = {}
    while off >= 0:
        prop = dt.get_property_by_offset(off)
        found[prop.name] = prop
        off = dt.next_property_offset(off, [libfdt.NOTFOUND])
    return found

def target(dt, prop):
    return dt.get_path(dt.node_offset_by_phandle(prop.as_uint32()))

def children(dt, path):
    node = dt.first_subnode(dt.path_offset(path), [libfdt.NOTFOUND])
    while node >= 0:
        yield dt.get_name(node)
        node = dt.next_subnode(node, [libfdt.NOTFOUND])

assert set(n for n in children(new, '/soc') if n.startswith('dcp@')) == {'dcp@' + a for a in addresses}
assert props(old,'/chosen') == props(new,'/chosen') and not any(p.startswith('aurora,') for p in props(new,'/chosen'))
assert not any(n.startswith('aurora,') for n in children(new, '/chosen'))
def sleep_properties(dt):
    p = props(dt, sleep)
    p['apple,pinctrl'] = target(dt, p['apple,pinctrl'])
    p.pop('phandle', None)
    return p
assert sleep_properties(new) == sleep_properties(old), 'Changed qualified sleep-controller properties'
assert props(new, sleep)['status'].as_str() == 'okay' and props(new, sleep)['apple,sleep-tested'] == b''
sp = props(new, south)
assert sp['compatible'].as_stringlist() == ['apple,t6020-display-power', 'apple,t8103-display-power']
assert sp['reg-names'].as_stringlist() == ['ps']
assert sp['reg'].as_uint32_list() == [2, 0x8e680000, 0, 0x8000] == props(new, pmgr)['reg'].as_uint32_list()
for index, addr in enumerate(addresses):
    path = '/soc/dcp@' + addr
    before = props(old, path); p = props(new, path)
    assert p.get('status', b'okay\0') == b'okay\0'
    assert (p['apple,dcp-index'].as_uint32() if 'apple,dcp-index' in p else 0) == index
    power = target(new, p['apple,display-power'])
    assert power == target(old, before['apple,display-power']), path
    if index < 3:
        continue
    assert power == south and 'apple,t6020-dcpext' in p['compatible'].as_stringlist()
    offsets = (0x1e8,0x1e0,0x1d0) if index == 3 else (0x238,0x230,0x220)
    for offset in offsets:
        domain = target(new, p['power-domains'])
        assert domain == f'{pmgr}/power-controller@{offset:x}', domain
        p = props(new, domain)
        assert p['#power-domain-cells'].as_uint32() == 0 and p['reg'].as_uint32_list() == [offset,4]
    assert 'power-domains' not in p
    print(f'DCP{index} @{addr} -> south PMGR ps; CPU/FE/SYS =', *(hex(n) for n in offsets))
print('Five enabled DCPs; dock05 sleep properties, display-power targets and static chosen preserved.')

def walk(dt, node=0, path=''):
    yield path or '/', node
    sub = dt.first_subnode(node, [libfdt.NOTFOUND])
    while sub >= 0:
        yield from walk(dt, sub, path + '/' + dt.get_name(sub))
        sub = dt.next_subnode(sub, [libfdt.NOTFOUND])

if len(sys.argv) == 4:
    base = libfdt.Fdt(Path(sys.argv[3]).read_bytes())
    a = {p: props(base, p) for p, _ in walk(base)}
    b = {p: props(new, p) for p, _ in walk(new)}
    changes = [f'node removed {p}' for p in sorted(a.keys() - b.keys())] + [f'node added {p}' for p in sorted(b.keys() - a.keys())]
    for p in sorted(a.keys() & b.keys()):
        for k in sorted(a[p].keys() | b[p].keys()):
            if k == 'phandle':
                continue
            if k not in b[p]: changes.append(f'removed {p}:{k}')
            elif k not in a[p]: changes.append(f'added {p}:{k}')
            elif bytes(a[p][k]) != bytes(b[p][k]): changes.append(f'changed {p}:{k}')
    assert changes, 'device tree identical to the base'
    print('Changes against the base device tree (phandle values ignored):')
    print('\n'.join('  ' + c for c in changes))
