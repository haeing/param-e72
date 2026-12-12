#!/usr/bin/env python3
"""Build the run tables of param-e72 from the existing sources.

  tables/runs.tsv   : one row per analysis run (beam time, parameter range, run list, momentum,
                      run type, target, HS field, TPCHit version, gate voltage, KVC position [mm], recorded triggers, note,
                      START comment of the DAQ misc/comment.txt)
  tables/scaler.tsv : per-run DAQ scaler summary (events, spills, TRIG-A..F before/after
                      prescale, prescale factors, DAQ efficiency, K/pi beam)

Sources (read only):
  tpc-calib/physics-runs/cobo-tdc-summary.tsv, event-slip-hodo/result/hul142-scan/summary.tsv  (event slip scans)
  tpc-calib/physics-runs/runs.tsv, excluded-runs.tsv   (2025 Nov + 2026 Apr physics runs)
  e72-calibration/hodo-btof/runs.tsv                   (2026 Nov 735 MeV/c runs)
  lists below for HS-off and 2026 Nov target / empty runs
  /group/had/sks/E72/JPARC2025Nov/share/scaler/scaler_<run>.txt

Usage: scripts/build-runs.py      (run from anywhere; overwrites the two tables)
"""
import csv, os, re

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GIT = '/home/had/haein/work/git'
TPC_RUNS = f'{GIT}/tpc-calib/physics-runs/runs.tsv'
COBO_SLIP = f'{GIT}/tpc-calib/physics-runs/cobo-tdc-summary.tsv'  # CoBo clock scan (cobo-tdc.cc)
HUL142 = f'{GIT}/tpc-calib/physics-runs/event-slip-hodo/result/hul142-scan/summary.tsv'  # HRTDC 142 shift
# HRTDC 142 shift where the hul142 scan has no result (2266: 17400 events): k from e72-calibration/kbeam/bht-match/all.txt
HUL142_ADD = {2266: '+9'}
EXCL = f'{GIT}/tpc-calib/physics-runs/excluded-runs.tsv'
BTOF_RUNS = f'{GIT}/e72-calibration/hodo-btof/runs.tsv'
SCALER = '/group/had/sks/E72/JPARC2025Nov/share/scaler/scaler_%05d.txt'

# parameter ranges (initializations) of the final confs
RANGES = [(2263, 2287), (2290, 2388), (2408, 2441), (2447, 2468), (2485, 2546), (2580, 2596),
          (2599, 2634), (2647, 2655), (2680, 2806), (3748, 3782), (4292, 4372), (4381, 4403),
          (4405, 4537), (4541, 4626)]
# HS-off runs (B = 0): FTOF momentum calibration and HTOF calibration
HSOFF = {r: 'FTOF' for r in (2581, 2585, 2587, 2589, 2590, 2592)}
HSOFF.update({r: 'HTOFcalib' for r in (2594, 2595, 2596)})
# 2026 Nov empty-target runs (735 MeV/c; all runs 4323-4429 are empty target, set below) and the LH2 runs used against them
EMPTY_N26 = [4328, 4362, 4413, 4414, 4415, 4417, 4419, 4420, 4421, 4422, 4424, 4426, 4427,
             4428, 4429]
LH2_N26_REF = [4458, 4460, 4461, 4462]
# corrections from the logbook (misc/comment.txt of the DAQ)
# runs missing in the sources: 2213 = 0.735 GeV/c Physics Run, same trigger, Vgem 297 V, Vgate +70/-69 as 2263-
ADD = {2213: dict(list='E72Physics_735_1', mom='735', type='E72Physics', target='LH2', hs='on', tpchit='',
                  vgate='+70/-69', note='added from the logbook; outside the TPC parameter ranges'),
       4323: dict(list='N26_735_1', mom='735', type='KBeam', target='empty', hs='on', tpchit='', vgate='',
                  note='added from the logbook: K-beam-only run, KBeam x1/8'),
       # Nov 2026, 0.715 GeV/c, empty target (logbook; not in the TPC run list)
       **{r: dict(list='N26_715_empty', mom='715', type=t, target='empty', hs='on', tpchit='', vgate='+70/-69.5',
                  note='added from the logbook (0.715 GeV/c empty-target runs of Nov 2026)')
          for r, t in ((4387, 'Beam'), (4388, 'KBeam'), (4392, 'KBeam'), (4393, 'E72Physics'), (4395, 'E72Physics'),
                       (4397, 'E72Physics'), (4399, 'E72Physics'), (4400, 'E72Physics'))},
       # Nov 2026, 0.755 GeV/c, empty target (logbook; not in the TPC run list)
       **{r: dict(list='N26_755_empty', mom='755', type=t, target='empty', hs='on', tpchit='', vgate='+70/-69.5',
                  note='added from the logbook (0.755 GeV/c empty-target runs of Nov 2026)')
          for r, t in ((4406, 'KBeam'), (4407, 'Beam'), (4408, 'E72Physics'), (4409, 'E72Physics'), (4410, 'E72Physics'))}}
# trigger of single-trigger runs without a scaler file whose DAQ comment does not name it (logbook): run: (trigger, PS)
TRIG_LOG = {4360: ('KBeam', 10), 4456: ('KBeam', 10)}
# physics runs without a scaler file whose DAQ comment has an empty trigger field (logbook: physics trigger set)
PHYS_LOG = {4393, 4408}
# KVC position [mm] from the pictures of the KVC card over the tape (e72-calibration/kvc-position, kvc-position.C,
# runs 2213-2276 = 250 mm): first run of the picture, beam momentum, position. A run takes the position of the last
# picture of its beam time and momentum at or before it (the first such picture if there is none before it).
KVC_PIC = [(2213, '735', 250.0), (2279, '735', 216.5), (2609, '715', 219.6), (2708, '755', 205.1), (2774, '715', 219.7),
           (4323, '735', 209.0), (4360, '735', 208.6), (4387, '715', 220.0), (4406, '755', 202.7), (4413, '735', 208.4),
           (4456, '735', 207.9), (4578, '735', 208.5)]
# beam times without a picture (logbook): (first run, last run, position)
KVC_LOG = [(3772, 4112, 212)]  # 2026 Apr
# logbook remarks (appended to the note column)
NOTES = {2299: 'logbook: event slip of HRTDC 142 (HUL; BHT U seg%4 = 0, 3 and COBO 0-7)',
         2318: 'logbook: event slip of HRTDC 142; data: CoBo 5-7 clocks out of step with CoBo 0-3 from event ~20k to '
               'the end (94 % of the events), CoBo 4 in 5-40 % of the events'}
# logbook remarks for run ranges (first, last, text), appended to the note column
NOTE_RANGES = [
    (2295, 2302, 'no TRIG-D (TRIG-D-PS = 0; the DAQ comment still lists Beam x1/3000)'),
    (2303, 2370, 'no TRIG-D (DAQ comment: Mp2 + Fwd + Beamx/KVCxMp2 x1/800 only)'),
]
# runs removed from the analysis run list
DROP = {2269: 'logbook check (short run, 761 events)', 2274: 'logbook check',
        2263: 'TPC data problem', 2278: 'TPC data problem', 2283: 'TPC data problem',
        2429: 'clock run (4875 events, no trigger recorded)',
        4324: 'clock run',
        4405: 'removed (logbook check)',
        **{r: 'not used (Nov 2026 4292-4322)' for r in range(4292, 4323)}}


def beamtime(r):
    return '2025Nov' if r < 3000 else '2026Apr' if r < 4000 else '2026Nov'


def prange(r):
    for a, b in RANGES:
        if a <= r <= b:
            return f'{a}_{b}'
    return ''


def kvc_pos(r, mom=''):
    for a, b, v in KVC_LOG:
        if a <= r <= b:
            return str(v)
    pics = [(f, v) for f, m, v in KVC_PIC if m == (mom or '735') and beamtime(f) == beamtime(r)]
    if not pics:
        return ''
    before = [x for x in pics if x[0] <= r]
    return f'{(before[-1] if before else pics[0])[1]:g}'


def read_tsv(path):
    with open(path) as f:
        rows = [l.rstrip('\n').split('\t') for l in f if l.strip() and not l.startswith('#')]
    return rows[0], rows[1:]


runs = {}
h, rows = read_tsv(TPC_RUNS)
for x in rows:
    d = dict(zip(h, x)); r = int(d['run'])
    runs[r] = dict(list=d['list'], mom=d['mom'], type=d['trig'], target='LH2', hs='on',
                   tpchit=d['tpchit'], vgate=d['vgate'], note='')
with open(BTOF_RUNS) as f:
    for l in f:
        if l.startswith('#') or not l.strip() or l.startswith('run'):
            continue
        r, mom, lst = l.split()[:3]; r = int(r)
        runs.setdefault(r, dict(list=lst, mom=mom, type='E72Physics', target='LH2', hs='on',
                                tpchit='', vgate='', note=''))
for r, t in HSOFF.items():
    runs.setdefault(r, dict(list=t, mom='', type=t, target='LH2', hs='off', tpchit='',
                            vgate='', note=''))
    runs[r].update(hs='off', type=t)
for r in EMPTY_N26:
    runs.setdefault(r, dict(list='N26_735_empty', mom='735', type='E72Physics', target='empty',
                            hs='on', tpchit='v3', vgate='', note=''))
    runs[r]['target'] = 'empty'
for r in LH2_N26_REF:
    runs.setdefault(r, dict(list='N26_735_lh2ref', mom='735', type='E72Physics', target='LH2',
                            hs='on', tpchit='v3', vgate='', note=''))
for r, d in ADD.items():  # logbook entries override what the run lists above give
    runs[r] = {**runs.get(r, {}), **d}
for r in runs:  # 2026 Nov: all runs 4323-4429 were taken with the empty target (logbook)
    if 4323 <= r <= 4429:
        runs[r]['target'] = 'empty'
# single-trigger runs of Nov 2026 listed as physics in the TPC run list (DAQ comment): not physics runs
for r, t in ((4323, 'KBeam'), (4325, 'KBeam'), (4327, 'Beam'), (4360, 'KBeam'), (4361, 'Beam'), (4413, 'KBeam'), (4414, 'Beam'), (4456, 'KBeam'), (4457, 'Beam')):  # x1/8, x1/8, x1/60, x1/10, x1/80, x1/10, x1/80, x1/10, x1/90
    if r in runs:
        runs[r]['type'] = t
for r in DROP:
    runs.pop(r, None)
h, rows = read_tsv(EXCL)
for x in rows:
    r = int(x[0])
    if r in runs:
        runs[r]['note'] = 'excluded: ' + x[1]

for r, t in NOTES.items():
    if r in runs:
        runs[r]['note'] = '; '.join(x for x in (runs[r]['note'], t) if x)
# event slips found in the data (tpc-calib scans), appended to the note column
h, rows = read_tsv(COBO_SLIP)
for x in rows:
    d = dict(zip(h, x)); r = int(d['run'])
    if r in runs and d['slip'] != '-':
        runs[r]['note'] = '; '.join(y for y in (runs[r]['note'], f"data: CoBo clock mismatch (cobo-tdc scan, lowest "
                                                f"in-step fraction {float(d['minfrac']):.2f})") if y)
h, rows = read_tsv(HUL142)
for x in rows:
    d = dict(zip(h, x)); r = int(d['run'])
    k = HUL142_ADD.get(r, d['k_best'])
    if r in runs and k not in ('+0', 'NA'):
        runs[r]['note'] = '; '.join(y for y in (runs[r]['note'], f"data: HRTDC 142 (BHT U seg%4 = 0, 3, CoBo clock TDC) "
                                                f"shifted by {k} events") if y)
for a, b, t in NOTE_RANGES:
    for r in runs:
        if a <= r <= b:
            runs[r]['note'] = '; '.join(x for x in (runs[r]['note'], t) if x)
# DAQ comment of the run (misc/comment.txt; START, else the first non-empty G_ON / G_OFF / STOP), as written
COMMENT = '/group/had/sks/E72/JPARC2025Nov/hddaq/e72_2025nov/misc/comment.txt'
com = {}
for l in open(COMMENT, errors='replace'):
    m = re.search(r'\[RUN (\d+)\] (START|G_ON\*?|G_OFF\*?|STOP)\s*: ?(.*)$', l.rstrip('\n'))
    if m and int(m.group(1)) in runs and not com.get(int(m.group(1))) and m.group(3).strip():
        com[int(m.group(1))] = m.group(3).replace('\t', ' ').strip()  # first non-empty comment of the run
for r in runs:
    runs[r]['daq_comment'] = com.get(r, '')

# scaler summary
keys = ['Event', 'Spill', 'K-Beam', 'Pi-Beam', 'Beam'] + [f'TRIG-{c}' for c in 'ABCDEF'] + \
       [f'TRIG-{c}-PS' for c in 'ABCDEF']
# DAQ-Eff = L1-Acc / L1-Req and Live/Real = Live-Time / Real-Time are recomputed from the integer counts at full
# precision (the scaler file prints them rounded to 6 digits); the four counts are appended after DAQ-Eff
xkeys = ['L1-Req', 'L1-Acc', 'Real-Time', 'Live-Time']
scols = ['run', 'start', 'stop', 'events'] + keys[1:] + [f'PS-{c}' for c in 'ABCDEF'] + \
        ['Live/Real', 'DAQ-Eff'] + xkeys
scal = {}
with open(f'{HERE}/tables/scaler.tsv', 'w') as f:
    f.write('# generated by scripts/build-runs.py from share/scaler/scaler_<run>.txt; PS-x = TRIG-x / TRIG-x-PS (prescale factor); '
            'DAQ-Eff = L1-Acc / L1-Req, Live/Real = Live-Time / Real-Time (full precision)\n')
    f.write('\t'.join(scols) + '\n')
    for r in sorted(runs):
        p = SCALER % r
        if not os.path.exists(p):
            f.write(f'{r}' + '\t' * (len(scols) - 1) + '\n'); continue
        v, start, stop = {}, '', ''
        scal[r] = v
        with open(p) as g:
            for l in g:
                if l.startswith('RUN '):
                    t = [x.strip() for x in l.split(' : ')]
                    if len(t) >= 3 and ' - ' in t[1]:
                        start, stop = [x.strip() for x in t[1].split(' - ', 1)]
                    continue
                t = l.split()
                if len(t) == 2 and t[0] in keys + xkeys + ['Live/Real', 'DAQ-Eff'] and t[0] not in v:
                    v[t[0]] = t[1]
        for a, b, k in (('L1-Acc', 'L1-Req', 'DAQ-Eff'), ('Live-Time', 'Real-Time', 'Live/Real')):
            if float(v.get(b, 0) or 0) > 0:
                exact = int(v[a]) / int(v[b])
                if k in v and abs(exact - float(v[k])) > 1e-6:
                    raise SystemExit(f'run {r}: {k} {v[k]} in the scaler file != {a}/{b} = {exact}')
                v[k] = repr(exact)
        ps = []
        for c in 'ABCDEF':
            a, b = float(v.get(f'TRIG-{c}', 0)), float(v.get(f'TRIG-{c}-PS', 0))
            ps.append(f'{a / b:.1f}' if b > 0 else '')
        f.write('\t'.join([str(r), start, stop, v.get('Event', '')] + [v.get(k, '') for k in keys[1:]]
                          + ps + [v.get('Live/Real', ''), v.get('DAQ-Eff', '')] + [v.get(k, '') for k in xkeys]) + '\n')

# trig: the triggers recorded by the DAQ, each with its definition, "A: Mp2 | B: Fwd | C: Beamx/KVCxMp2 (1/800)".
#   presence and prescale: the scaler (TRIG-x-PS > 0, 1/N = TRIG-x / TRIG-x-PS); runs without a scaler file: the
#   DAQ comment, marked "(comment)".
#   definitions: physics runs (TRIG-A and TRIG-B recorded) take the physics trigger set of the beam time (PHYS);
#   runs with a single trigger (Beam, KBeam, FTOF, HTOF calibration) take the trigger named in the DAQ comment.
#   The trigger list in the DAQ comment is not used for physics runs: it is often stale (2423-2453 list
#   C x1/800 and no D, the scaler has C 1/200 and D 1/600; 2295-2302 list D, none recorded).
# physics trigger set (all beam times; HTOF segments 1-origin):
#   A = KBeam x /KVC x HTOF Mp2, B = KBeam x /KVC x HTOF forward (seg 10-30), C = Beam x /KVC x HTOF Mp2, D below
#   (DAQ comment: "Mp2", "Fwd", "Beamx/KVCxMp2"); Mp2 without seg 6 up to 2347, without seg 1 and 6 from 2349
PHYS = {bt: ('KBeam x /KVC x HTOF-Mp2', 'KBeam x /KVC x HTOF-Fwd (seg 10-30)', 'Beam x /KVC x HTOF-Mp2', 'KBeam')
        for bt in ('2025Nov', '2026Apr', '2026Nov')}


def phys_def(r):
    d = list(PHYS[beamtime(r)])
    if beamtime(r) == '2025Nov':  # TRIG-D = Beam x1/3000 up to 2292, none 2295-2370, KBeam x1/600 from 2372
        d[3] = 'Beam' if r <= 2292 else 'KBeam'
    m = 'HTOF-Mp2 (w/o seg 6)' if r <= 2347 else 'HTOF-Mp2 (w/o seg 1,6)'
    return [x.replace('HTOF-Mp2', m) for x in d]


def single_trig(t):
    # trigger named in the DAQ comment of a single-trigger run: Beam x1/90, KBeam x1/9, BeamxMp3 x1/1, Beamx1/4, ...
    m = re.search(r'((?:K|P)?B(?:eam|EAM)(?:xMp3|\(\d+-\d+\))?)\s*x\s*1/(\d+)', t) or \
        re.search(r'((?:K|P)?B(?:eam|EAM)(?:xMp3)?)\s*x\s*(\d+)', t)
    if not m:
        return None
    # one spelling for the trigger names (the DAQ comments of 2026 Apr write BEAM, KBEAM(4-10))
    n = re.sub(r'^(K|P)?BEAM', lambda x: (x.group(1) or '') + 'Beam', m.group(1))
    n = re.sub(r'\((\d+-\d+)\)$', r' (BH2 \1)', n)
    return n, int(m.group(2))


def trig(r):
    t = runs[r].get('daq_comment', '')
    v = scal.get(r)
    if v:
        rec = []
        for c in 'ABCDEF':
            a, b = float(v.get(f'TRIG-{c}', 0) or 0), float(v.get(f'TRIG-{c}-PS', 0) or 0)
            if b > 0 and a / b < 1e5:  # a few stray TRIG-E-PS counts (PS ~ 1e7) are not a recorded trigger
                rec.append((c, float(f'{a / b:.2g}')))  # nominal prescale (2 significant digits: 2999 -> 3000)
        if not rec:
            return 'none recorded'
        cs = [c for c, _ in rec]
        if 'A' in cs and 'B' in cs:
            d = dict(zip('ABCD', phys_def(r)))
        else:
            st = single_trig(t)
            d = {'A': st[0] if st else '?'}
        return ' | '.join(f'{c}: {d.get(c, "?")}' + (f' (1/{ps:.0f})' if ps >= 1.5 else '') for c, ps in rec)
    if re.search(r'Mp2|Fwd|trig: Physics', t):  # physics run: prescales of C, D as listed in the comment
        d, ps = phys_def(r), re.findall(r'x\s*1/(\d+)', t)
        n = 2 + len(ps) if re.search(r'Mp2|Fwd', t) else 4
        return '(comment) ' + ' | '.join(f'{c}: {d[i]}' + (f' (1/{ps[i - 2]})' if 2 <= i < 2 + len(ps) else '')
                                         for i, c in enumerate('ABCD'[:n]))
    if r in PHYS_LOG:  # physics run whose DAQ comment has an empty trigger field: trigger set of the next runs
        d = phys_def(r)
        return '(logbook) ' + ' | '.join(f'{c}: {d[i]}' + {2: ' (1/200)', 3: ' (1/600)'}.get(i, '') for i, c in enumerate('ABCD'))
    if r in TRIG_LOG:  # trigger from the logbook where the DAQ comment does not name it
        return '(logbook) A: %s (1/%d)' % TRIG_LOG[r]
    st = single_trig(t)
    if st:
        return f'(comment) A: {st[0]}' + (f' (1/{st[1]})' if st[1] > 1 else '')
    return '(comment) ' + (t or '-')

cols = ['run', 'beamtime', 'range', 'list', 'mom', 'type', 'target', 'hs', 'tpchit', 'vgate', 'kvc_pos', 'trig', 'note', 'daq_comment']
with open(f'{HERE}/tables/runs.tsv', 'w') as f:
    f.write('# generated by scripts/build-runs.py; edit the sources or the lists in the script, not this file\n')
    f.write('\t'.join(cols) + '\n')
    for r in sorted(runs):
        d = runs[r]; d['kvc_pos'] = kvc_pos(r, d['mom']); d['trig'] = trig(r)
        f.write('\t'.join([str(r), beamtime(r), prange(r)] + [d[k] for k in cols[3:]]) + '\n')

print(f'runs: {len(runs)}')
