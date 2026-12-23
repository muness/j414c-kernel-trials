#!/usr/bin/python3 -I
"""check-marker.py <trial> <trial> <trial> ...: render each trial's marker helper and exercise its
state machine on a scratch file (generalizes ave5676/check-marker.py), then the chain decisions of
a queue of all the named trials in order, then the same helper under a promoted home record
(factory/promote). No boot-volume I/O."""
import json
import runpy
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from render import render

READY = b'ready\nm1n1/j414c-dock05.bin\n'
assert len(sys.argv) > 3 and len(set(sys.argv[1:])) == len(sys.argv) - 1, 'name at least three distinct trials'
names = sys.argv[1:]
with tempfile.TemporaryDirectory() as t:
    t = Path(t)
    markers = {}
    for n in names:
        # An empty root: no home record, so dock05 is the home whatever this machine has recorded.
        render(n, f'7.3.0-j414c-pmbase-0123abcd', t / n, [f'ROOT={t}/empty-root'])
        markers[n] = runpy.run_path(str(t / n / 'marker'))
    for name, x in markers.items():
        assert x['ready'] == READY and len(x['armed']) == len(x['spent']) == len(READY) == 28
        assert x['armed'] == f'armed\nm1n1/j414c-{name}.bin\n'.encode() and x['spent'] == b'spent' + x['armed'][5:]
        # What aura takes (tested/aura/rust/src/trial.rs armed_path): the second line of an armed marker only.
        rest = x['armed'].removeprefix(b'armed\n'); assert rest[:rest.index(b'\n')] == x['stage_path'].encode()
        assert not x['spent'].startswith(b'armed\n') and not READY.startswith(b'armed\n')
        p = t / 'aura-try'
        for before, after in [('ready', 'armed'), ('spent', 'ready'), ('armed', 'ready')]:
            p.write_bytes(x[before])
            with p.open('r+b') as f:
                x['transition'](f.fileno(), x[before], x[after])
            assert p.read_bytes() == x[after]
        foreign = [m['spent'] for n, m in markers.items() if n != name] + [m['armed'] for n, m in markers.items() if n != name]
        bad = [x['spent'][:-1], x['spent'] + b'!', b'spent\nm1n1/j414c-dock05.bin\n', b'armed\nm1n1/j414c-dock05.bin\n',
               READY, x['armed'], b'', b'\0' * 28, *foreign]
        for data in bad:
            p.write_bytes(data)
            with p.open('r+b') as f:
                try:
                    x['transition'](f.fileno(), x['spent'], READY)
                except SystemExit:
                    pass
                else:
                    raise AssertionError(data)
            assert p.read_bytes() == data
        p.write_bytes(x['spent']); (t / 'link').hardlink_to(p)
        with p.open('r+b') as f:
            try:
                x['transition'](f.fileno(), x['spent'], READY)
            except SystemExit:
                pass
            else:
                raise AssertionError('hard link accepted')
        (t / 'link').unlink()
        # Which boot may restore. The release is shared; the booted Stage 2 is not.
        rf, rel, dt = x['restore_from'], x['trial'], x['stage_path'].encode() + b'\0'
        assert rf(rel, dt, False, x['spent']) == x['spent']
        assert rf(rel, dt, True, x['spent']) is None, 'arming boot restored'
        assert rf(rel, b'm1n1/j414c-dock05.bin\0', False, x['spent']) is None, 'dock05 Stage 2 restored'
        for other in markers.values():
            if other is not x:
                assert rf(rel, other['stage_path'].encode() + b'\0', False, x['spent']) is None, 'sibling trial restored'
                assert rf(rel, dt, False, other['spent']) is None, 'foreign marker restored'
        assert rf(rel, None, False, x['spent']) is None
        assert rf(rel, dt, False, x['armed']) is None and rf(rel, dt, False, READY) is None
        assert rf('7.3.0-j414c-dock05-5b79c388', None, False, x['spent']) is None
        assert rf(x['fallback'], None, False, x['spent']) == x['spent'] and rf(x['fallback'], None, False, x['armed']) == x['armed']
        assert rf(x['fallback'], None, False, READY) is None and rf(x['fallback'], None, True, x['spent']) is None
        print(f'{name}: transitions verified; truncated, extended, dock05, sibling-trial, wrong-state, empty and linked '
              'markers refused; restore only on its own Stage 2 or the RC fallback, never on the arming boot')

    # Queue of all named trials, in order. ctx() is what the next trial's marker reads on the
    # previous trial's boot after that trial saved its logs; each change below must refuse.
    rel = '7.3.0-j414c-pmbase-0123abcd'
    queue = ['0' * 32]

    def ctx(prev, nxt, **over):
        c = dict(release=rel, dt=f'm1n1/j414c-{prev}.bin'.encode() + b'\0', boot='b-' + prev + '\n', marker=READY,
                 prev=prev, prev_release=rel, prev_returned='b-' + prev + '\n', prev_identity='ok', prev_next=nxt,
                 prev_queue=queue, queue=queue, used=[], once=True, others_pending=[])
        c.update(over)
        return c
    for prev, nxt in zip(names, names[1:]):
        cr = markers[nxt]['chain_refusal']
        assert cr(ctx(prev, nxt)) is None, (prev, nxt)
        other = next(n for n in names if n not in (prev, nxt))
        bad = {
            'dock05 boot': dict(release='7.3.0-j414c-dock05-5b79c388', dt=b'm1n1/j414c-dock05.bin\0'),
            'RC fallback boot': dict(release='7.3.0-7-1-ARCH', dt=None),
            'its own boot (a loop)': dict(dt=f'm1n1/j414c-{nxt}.bin'.encode() + b'\0'),
            'a third trial\'s boot': dict(dt=f'm1n1/j414c-{other}.bin'.encode() + b'\0'),
            'kernel of another release': dict(release='7.3.0-j414c-pmflr1-01234567'),
            'previous did not return this boot': dict(prev_returned='b-earlier\n'),
            'previous identity failed': dict(prev_identity='failed'),
            'previous names another trial': dict(prev_next=other),
            'previous pointer already taken': dict(prev_next=''),
            'another queue': dict(prev_queue=['1' * 32]),
            'not queued': dict(queue=[]),
            'already armed once (pending)': dict(used=['pending']),
            'already ran (consumed, started)': dict(used=['consumed', 'started']),
            'cancelled': dict(used=['cancelled']),
            'one-shot files gone': dict(once=False),
            'another trial pending': dict(others_pending=['/var/lib/j414c-x/pending']),
            'marker armed': dict(marker=markers[nxt]['armed']),
            'marker spent': dict(marker=markers[prev]['spent']),
        }
        for why, over in bad.items():
            assert cr(ctx(prev, nxt, **over)) is not None, (prev, nxt, why)
        assert cr(ctx(nxt, nxt)) is not None, 'self chain'
    # Walk the queue: each arm uses the trial's one shot, so no trial can be armed twice and the
    # queue ends after len(names) boots.
    used = {n: [] for n in names}
    for prev, nxt in zip(names, names[1:]):
        assert markers[nxt]['chain_refusal'](ctx(prev, nxt, used=used[nxt])) is None
        used[nxt] = ['pending', 'consumed', 'started', 'returned']
    for p_, n_ in zip(names, names[1:]):
        assert markers[n_]['chain_refusal'](ctx(p_, n_, used=used[n_])) is not None, 'second arm accepted'
    print(f'queue {" -> ".join(names)}: each step accepted only on the previous trial\'s boot after it returned, '
          f'with its identity ok, its pointer naming the next trial in the same queue, the next trial unused '
          f'and the marker ready; {len(bad)} variations refused per step; no trial armable twice')

    # A promoted home (factory/promote writes /var/lib/j414c-home/home.json): trials return to it,
    # are armed only from it (or a settled trial boot), and never treat dock05 as home.
    hr = t / 'homeroot'; (hr / 'var/lib/j414c-home').mkdir(parents=True)
    h = dict(name='pmhome', release='7.3.0-j414c-pmhome-89abcdef', stage='m1n1/j414c-pmhome.bin', stage_sha256='1' * 64,
             uki='j414c-pmhome.efi', uki_sha256='2' * 64, ack='/usr/local/libexec/j414c-home-ack', verify=['/var/lib/j414c-home/verify'])
    (hr / 'var/lib/j414c-home/home.json').write_text(json.dumps(h))
    n = names[0]
    render(n, rel, t / ('home-' + n), [f'ROOT={hr}'])
    x = runpy.run_path(str(t / ('home-' + n) / 'marker'))
    hready = b'ready\nm1n1/j414c-pmhome.bin\n'
    assert x['ready'] == hready and x['home']['name'] == 'pmhome'
    p = t / 'aura-try'
    for before, after in [('ready', 'armed'), ('spent', 'ready'), ('armed', 'ready')]:
        p.write_bytes(x[before])
        with p.open('r+b') as f:
            x['transition'](f.fileno(), x[before], x[after])
        assert p.read_bytes() == x[after]
    for data in [READY, b'spent\nm1n1/j414c-pmhome.bin\n', b'armed\nm1n1/j414c-pmhome.bin\n']:
        p.write_bytes(data)
        with p.open('r+b') as f:
            try:
                x['transition'](f.fileno(), x['ready'], x['armed'])
            except SystemExit:
                pass
            else:
                raise AssertionError(f'armed from {data!r} under a promoted home')
        assert p.read_bytes() == data
    ab = x['arm_boot_refusal']
    none = dict(running=None, running_release=None, running_returned=None, running_started=False, running_once=False, boot='b\n')
    assert ab(dict(none, release=h['release'], dt=b'm1n1/j414c-pmhome.bin\0')) is None, 'home boot refused'
    assert ab(dict(none, release='7.3.0-j414c-dock05-5b79c388', dt=b'm1n1/j414c-dock05.bin\0')) is not None, 'dock05 accepted as home'
    assert ab(dict(none, release=h['release'], dt=b'm1n1/j414c-dock05.bin\0')) is not None, 'home release on another Stage 2'
    # Arming the home for the reboot that ends this trial: only on the trial's own boot, after it
    # returned the marker on this boot, with nothing pending and the marker ready for the home.
    ha, own = x['home_arm_refusal'], x['stage_path'].encode() + b'\0'
    good = dict(release=rel, dt=own, boot='b\n', returned='b\n', marker=hready, pending=[])
    assert ha(good) is None
    for why, over in {
        'the home boot': dict(release=h['release'], dt=b'm1n1/j414c-pmhome.bin\0'),
        'the RC': dict(release=x['fallback'], dt=None),
        'another Stage 2 with this release': dict(dt=b'm1n1/j414c-pmhome.bin\0'),
        'not returned on this boot': dict(returned='earlier\n'),
        'never returned': dict(returned=''),
        'a trial pending': dict(pending=['/var/lib/j414c-x/pending']),
        'marker spent by this trial': dict(marker=x['spent']),
        'marker armed for this trial': dict(marker=x['armed']),
        'marker already armed for the home': dict(marker=b'armed\nm1n1/j414c-pmhome.bin\n'),
        'marker spent by the home': dict(marker=b'spent\nm1n1/j414c-pmhome.bin\n'),
        'dock05 marker': dict(marker=READY),
    }.items():
        assert ha(dict(good, **over)) is not None, why
    p.write_bytes(hready)
    with p.open('r+b') as f:
        x['transition'](f.fileno(), x['ready'], b'armed' + x['ready'][5:])
    assert p.read_bytes() == b'armed\nm1n1/j414c-pmhome.bin\n'
    rf = x['restore_from']
    assert rf(h['release'], b'm1n1/j414c-pmhome.bin\0', False, x['spent']) is None, 'home boot restored a trial marker'
    # The home boot the hand-off started over this trial's spent marker: recorded as the return,
    # with the marker left to the home's acknowledgement. Only the home's own Stage 2 and release,
    # only the home's marker (spent before the acknowledgement, ready after), never the arming boot.
    rh, hdt, hspent = x['returned_by_handoff'], b'm1n1/j414c-pmhome.bin\0', b'spent\nm1n1/j414c-pmhome.bin\n'
    assert rh(h['release'], hdt, False, hspent) and rh(h['release'], hdt, False, hready)
    assert not rh(h['release'], hdt, True, hready), 'the arming boot counted as a return'
    for cur in [x['spent'], x['armed'], b'armed\nm1n1/j414c-pmhome.bin\n', READY, b'', hspent + b'!']:
        assert not rh(h['release'], hdt, False, cur), cur
    assert not rh(h['release'], x['stage_path'].encode() + b'\0', False, hspent), 'the trial\'s own boot counted as a hand-off return'
    assert not rh(h['release'], None, False, hspent) and not rh(h['release'], b'm1n1/j414c-dock05.bin\0', False, hspent)
    assert not rh(x['fallback'], None, False, hspent) and not rh(rel, hdt, False, hspent), 'another release counted as the home'
    assert rf(h['release'], hdt, False, hspent) is None and rf(h['release'], hdt, False, hready) is None
    malformed = dict(h, stage='m1n1/j414c-other1.bin')
    (hr / 'var/lib/j414c-home/home.json').write_text(json.dumps(malformed))
    try:
        runpy.run_path(str(t / ('home-' + n) / 'marker'))
    except SystemExit as e:
        assert 'malformed home record' in str(e)
    else:
        raise AssertionError('malformed home record accepted')
    print(f'{n} under home pmhome: returns ready(pmhome); arms only from ready(pmhome) and from the home\'s own Stage 2, '
          'never from dock05\'s; a home boot over this trial\'s spent marker is a return that leaves the marker alone; '
          'a malformed home record stops the helper')
