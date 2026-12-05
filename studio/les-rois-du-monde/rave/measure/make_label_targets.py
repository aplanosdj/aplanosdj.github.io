#!/usr/bin/env python3
"""Move the reference targets of analyze.py (track B) toward the Mama Told Ya catalogue, using the rule table of
the label study (mty_check.md, section 5 "Règle"; written by its scripts/check/rule_table.py).

    python3 measure/make_label_targets.py ref_targets.json rule_table.json OUT.json
            [--keep KEY[,KEY...]] [--move KEY=VALUE ...]

rule_table.json has one row per measure of analyze.py: {key, tol, unit, B_same_def, B_labelled, rule_moves, move,
...}. A row with rule_moves true carries `move`, in the metric's own unit (LU, dB), to add to track B's value.

Where a move goes. The study compared the 16 loudest consecutive bars with a kick of each label track with track B
measured the same way (B_same_def; in track B the script picks bars 105-119), then applied the gap to the target of the plan,
which comes from track B's LABELLED DROP: bars 113-119 and 162-176, the type `full_drop` of ref_targets.json
(B_labelled). analyze.py often reads one metric in several places (a band in four section types, the drop loudness
per section, the pump in three types). A move is applied only where analyze.py compares the metric for the
labelled drop: see fields_for() below, with the reason for every place left out. Fields that analyze.py does not
read stay as they are, and so do all fields of a metric whose rule does not move.

Output: OUT.json = ref_targets.json with the moved fields, meta.title changed, and meta.label_rule =
{source: <rule table path>, moves: {key: move}}. Every other field is copied unchanged (same key order, same
float text). The script checks that B_labelled of every mapped row equals the value of the field it maps to, and,
after writing, that no other field changed.

Options (none by default):
  --keep KEY,...   leave these metrics at track B although the rule moves them (recorded in
                   meta.label_rule.kept_at_track_b). The study names four exceptions this way (section 5,
                   "Exceptions nommées"): band_120-250_db, band_4-8k_db, band_8-16k_db, hats_gt7k_re_fullband_db.
  --move KEY=VALUE apply this move instead of the rule's (or as well as the rule's moves, for a metric the rule
                   table has no row for, e.g. kick_share_20_60_db). Recorded in meta.label_rule.not_from_rule_table.

Reading analyze.py's report with the label file (checked on track B, session of 5 December 2026):
  * whole_file.plr_db stays at track B (7.9): with the true-peak ceiling of -0.5 dBTP and an integrated -7.34 LUFS
    the PLR is 6.84 and the row fails by about 1 dB. Judge the peak by the true-peak and integrated rows instead.
  * The pump depth row is two-sided (8.54 +/- 2 dB passes 6.54-10.54); the study asks for at least 8.5 dB. The pump
    shape rows (second half minus first half, the 16th slots, the curve) keep track B's 7.2 dB duck: a duck deeper
    than about 9.5 dB fails them while the depth row is ok. Expected with a deeper pump.
  * Only PEAK 1 and PEAK 2 (the labelled drop) and the full-drop type move -0.67 LU; the "re drop" column of the
    other sections reads about -0.7 even on track B itself.
  * The nine full-drop band targets of the study variant add up to 0.967 of the full band: a mix with exactly that
    shape reads every band about +0.13 dB over target (well inside the 1.5 dB tolerance).
  * The text report still says "against track B"; name its output files *_mty.

The repo's ref_targets_mty.json is the study's variant (mty_check.md section 5, named exceptions kept at track B):
    python3 measure/make_label_targets.py ref_targets.json measure/mty_rule_table.json ref_targets_mty.json \
        --keep band_120-250_db,band_4-8k_db,band_8-16k_db,hats_gt7k_re_fullband_db \
        --move kick_share_20_60_db=+1 --move kick_share_250_2k_db=-1

Standard library only.
"""
import argparse
import copy
import json
import os
import re
import sys

BAND_NAMES = ['20-60', '60-120', '120-250', '250-500', '500-1k', '1-2k', '2-4k', '4-8k', '8-16k']
B_CHECK_TOL = 0.002     # ref_targets.json keeps 3 decimals, rule_table.json 4: the same value differs by <= 0.0005


def drop_sections(tg):
    """Indexes of tg['sections'] that ARE the labelled drop: a section whose bars cover one bar range of
    types.full_drop and add nothing but kick-dropout bars. In track B: Peak 1 (113-120) and Peak 2 (162-177)."""
    ranges = tg['types']['full_drop']['bars']
    dropout = set(tg['kick_layout']['kick_dropout_bars_after_kick'])
    out = []
    for i, s in enumerate(tg['sections']):
        a, b = s['bars']
        for ra, rb in ranges:
            if a <= ra and rb <= b and set(range(a, b + 1)) - set(range(ra, rb + 1)) <= dropout:
                out.append(i)
                break
    return out


def fields_for(tg):
    """rule-table key -> list of paths (tuples of keys) of the fields of ref_targets.json that analyze.py compares
    that metric with, for the labelled drop. The first path is the one whose value must equal B_labelled."""
    F = {}

    # ---- loudness, whole file. analyze.py section 1, row "Integrated loudness": tg['whole_file']['integrated_lufs'].
    # One value for the whole file, so it moves. Left alone:
    #  - whole_file.plr_db: PLR = true peak - integrated. The study keeps PLR out of the rule (true peaks of MP3 copies
    #    are not reliable, mty_check.md section 1). Reaching -7.3 LUFS with the same true peak raises the measured PLR
    #    by 0.33 dB against an unchanged target (tolerance 1 dB).
    #  - whole_file.max_short_term_lufs (info row, no tolerance), rms_dbfs (not read), crest_db_whole_file (its own
    #    metric, not in the rule), loudness_range_lu (rule: keep).
    F['integrated_lufs'] = [('whole_file', 'integrated_lufs')]

    # ---- drop loudness, short-term median. analyze.py reads it in two places:
    #  - types.full_drop.short_term_lufs_median (drop_ref): res['drop_gap_lu'] ("Full drop: x LU against the reference
    #    drop") and the reference of the "re drop" column of every section. This is the labelled drop itself
    #    (B_labelled -5.7273 = -5.727): it moves.
    #  - sections[].short_term_lufs_median: one row per section ("2. SECTIONS"). Peak 1 (113-120) and Peak 2 (162-177)
    #    are the labelled drop plus their kick-dropout bar (drop_sections()): they move by the same amount, so their
    #    rows and drop_gap agree. The other sections are left: the study measured no other part of the label tracks;
    #    Peak 3 (riff) and Drop 1a-1d / Drop 2a are drops of track B but not the labelled drop; the break depth under
    #    the drop is kept by the rule (contrast.* untouched); and integrated loudness moves only half as much as the
    #    drop (-0.33 against -0.67 LU), so the study does not shift the whole track. Consequence, by design: for every
    #    section other than Peak 1 and Peak 2, the reference "re drop" value rises by the drop move (the section is
    #    expected 0.67 LU closer to the drop than in track B).
    #  Not read by analyze.py, left as they are: types.full_drop.lufs_bar_median, sections[].lufs_bar_median,
    #  lufs_per_bar.
    F['drop_short_term_lufs'] = [('types', 'full_drop', 'short_term_lufs_median')] + \
        [('sections', i, 'short_term_lufs_median') for i in drop_sections(tg)]

    # ---- band levels re full band. analyze.py section 4 reads types[k].band_balance_db_re_fullband for the four
    # MAIN_TYPES: full_drop, groove_no_lead, breakdown, build_up. Only full_drop is the labelled drop
    # (B_labelled = full_drop's values, e.g. 20-60 Hz -10.0088 = -10.009). groove_no_lead (kick + bass + hats, no
    # lead, bars 25-39 and 194-208) is not what the study measured (the 16 loudest bars with a kick); breakdown and
    # build_up have neither kick nor bass. The other types of the file (drop_riff, drop_hats_low, ...) are not
    # compared on bands. Moving a full_drop band does not change the kind of any row: every full_drop band stays far
    # above the "empty band" floor of -30 dB that analyze.py uses for its band and stereo rows.
    for n in BAND_NAMES:
        F['band_%s_db' % n] = [('types', 'full_drop', 'band_balance_db_re_fullband', n)]

    # ---- hats above 7 kHz, level re full band. analyze.py section 5 reads types[k].hat_db_gt7k_re_fullband for
    # full_drop, groove_no_lead and drop_riff. Only full_drop (B_labelled -20.8163 = -20.816). drop_riff (Peak 3,
    # 178-192) is a drop of track B but not the labelled drop, and the label figure is not split by arrangement.
    F['hats_gt7k_re_fullband_db'] = [('types', 'full_drop', 'hat_db_gt7k_re_fullband')]

    # ---- pump depth, 150 Hz-2 kHz. analyze.py section 6 reads pump[k].total.metrics.depth_db for PUMP_TYPES:
    # full_drop, groove_no_lead, drop_riff. Only full_drop (B_labelled 7.2039 = 7.204). Left as they are:
    # sections[].pump_depth_db (no row compares it), pump[k].side (not compared), dip_db / recovered_db (not read),
    # and the shape rows of the same block (second half minus first half, 16th slots, curve RMS): separate metrics
    # that the rule table does not move.
    F['pump_depth_db'] = [('pump', 'full_drop', 'total', 'metrics', 'depth_db')]

    # ---- bass minus kick body, 20-120 Hz. analyze.py section 7 reads pump[k].low_20_120.bass_minus_kick_db for
    # groove_no_lead and full_drop. Only full_drop (B_labelled -10.9598 = -10.96). Its info rows kick_body_peak_db and
    # bass_level_db are measures of their own, with no tolerance and no rule: left as they are.
    F['bass_minus_kick_db'] = [('pump', 'full_drop', 'low_20_120', 'bass_minus_kick_db')]

    # ---- rows the rule table does not move today. Mapped the same way (labelled drop) so that B_labelled checks the
    # mapping, and so that a later rule table that moves them is applied in the same place.
    F['crest_db_bar_median'] = [('types', 'full_drop', 'crest_db_bar_median')]     # also read for the 3 other main types
    F['loudness_range_lu'] = [('whole_file', 'loudness_range_lu')]
    F['side_mid_above_250_db'] = [('types', 'full_drop', 'side_mid_db_above_250')]
    F['hats_offbeat_minus_onbeat_db'] = [('types', 'full_drop', 'hat_offbeat_minus_onbeat_db')]
    F['pump_floor_ms'] = [('pump', 'full_drop', 'total', 'metrics', 't_fall_to_floor_ms')]

    # ---- kick shares: no row in rule_table.json (the study reads them in scripts/check/kick_shares.py and moves them
    # in mty_check.md section 5: 20-60 Hz +1 dB, 120-250 Hz -1 dB, 250 Hz-2 kHz -1 dB). analyze.py section 8 reads
    # kick.share_* for the kick-only bars (9-16), where the study read them too. Applied only through --move.
    F['kick_share_20_60_db'] = [('kick', 'share_20_60_db')]
    F['kick_share_60_120_db'] = [('kick', 'share_60_120_db')]
    F['kick_share_250_2k_db'] = [('kick', 'share_250_2k_db')]
    return F


# Metrics of the rule table that have no field to move additively. The script stops if the rule moves one of them.
NOT_MAPPABLE = {
    'side_mid_below_120_db': 'analyze.py judges it against a fixed limit (side 20 dB under mid) and derives '
                             'correlation_below_120 from it',
    'pump_back50_ms': 'analyze.py reads pump.full_drop.total.metrics.t_recover_50pct_beats, in beats: a move in ms '
                      'needs a conversion',
    'kick_peak_hz_before_offbeat': 'the label figure is the frequency of the kick spectrum peak, moved in semitones; '
                                   'analyze.py compares the kick pitch at 100, 140 and 190 ms',
    'break_median_minus_drop_lu': "the study's break depth (median under the 16 loudest bars, track B -6.05 LU) is "
                                  "none of analyze.py's contrast values (-8.56 bar median, -7.54 short-term)",
    'kick_share_120_250_db': 'analyze.py does not compare it',
}


def get(d, path):
    for k in path:
        d = d[k]
    return d


def put(d, path, v):
    for k in path[:-1]:
        d = d[k]
    d[path[-1]] = v


def show(tg, path):
    """('sections', 11, 'x') -> sections[Peak 1].x ; ('types', 'full_drop', 'band...', '20-60') -> ...['20-60']"""
    s = ''; d = tg
    for k in path:
        if isinstance(k, int):
            s += '[%s]' % (d[k].get('name', k) if isinstance(d[k], dict) else k)
        elif re.fullmatch(r'[A-Za-z_]\w*', k):
            s += ('.' if s else '') + k
        else:
            s += "['%s']" % k
        d = d[k]
    return s


def leaves(d, path=()):
    if isinstance(d, dict):
        for k, v in d.items():
            yield from leaves(v, path + (k,))
    elif isinstance(d, list):
        for i, v in enumerate(d):
            yield from leaves(v, path + (i,))
    else:
        yield path, d


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def parse_args(argv):
    ap = argparse.ArgumentParser(description='Move the analyze.py targets of track B toward Mama Told Ya (label rule).')
    ap.add_argument('targets', help='ref_targets.json (track B)')
    ap.add_argument('rule_table', help='rule_table.json of the label study')
    ap.add_argument('out', help='output targets file')
    ap.add_argument('--keep', action='append', default=[], metavar='KEY[,KEY...]',
                    help='leave these metrics at track B although the rule moves them')
    ap.add_argument('--move', action='append', default=[], metavar='KEY=VALUE',
                    help='apply this move (metric unit) instead of the rule table, or in addition to it')
    return ap.parse_args(argv)


def main(argv=None):
    a = parse_args(argv)
    src = json.load(open(a.targets))
    rt = json.load(open(a.rule_table))
    rows = {r['key']: r for r in rt['rows']}
    F = fields_for(src)
    errors = []; warnings = []

    # 1. the mapping must hold track B's labelled values
    for key, r in rows.items():
        if key not in F:
            if r.get('rule_moves'):
                errors.append('%s: the rule moves it (%+.4f) but %s' % (key, r['move'], NOT_MAPPABLE.get(key, 'no field is mapped for it')))
            continue
        paths = F[key]
        if not paths:
            errors.append('%s: no field found in %s' % (key, a.targets))
            continue
        for p in paths:
            if not is_num(get(src, p)):
                errors.append('%s: %s is not a number' % (key, show(src, p)))
        bl = r.get('B_labelled')
        if bl is not None and is_num(get(src, paths[0])) and abs(get(src, paths[0]) - bl) > B_CHECK_TOL:
            (errors if r.get('rule_moves') else warnings).append(
                '%s: B_labelled %.4f but %s = %s' % (key, bl, show(src, paths[0]), get(src, paths[0])))
        if r.get('rule_moves') and not r.get('move'):
            errors.append('%s: rule_moves true with a zero move' % key)
        if not r.get('rule_moves') and r.get('move'):
            warnings.append('%s: rule_moves false, move %r ignored' % (key, r['move']))

    # 2. the moves: the rule, minus --keep, plus --move
    moves = {k: float(r['move']) for k, r in rows.items() if r.get('rule_moves')}
    kept = {}
    for k in [x.strip() for arg in a.keep for x in arg.split(',') if x.strip()]:
        if k not in moves:
            errors.append('--keep %s: not a row that the rule moves' % k)
        else:
            kept[k] = moves.pop(k)
    given = {}
    for arg in a.move:
        k, _, v = arg.partition('=')
        k = k.strip()
        try:
            v = float(v)
        except ValueError:
            errors.append('--move %s: VALUE is not a number' % arg); continue
        if k not in F:
            errors.append('--move %s: %s' % (arg, NOT_MAPPABLE.get(k, 'unknown metric (known: %s)' % ', '.join(sorted(F)))))
            continue
        given[k] = {'rule_move': moves.get(k, kept.get(k, 0.0)), 'given': v}
        kept.pop(k, None)
        moves[k] = v
    # a field must not be moved by two metrics
    owner = {}
    for k in moves:
        for p in F.get(k, []):
            if p in owner:
                errors.append('%s moved by both %s and %s' % (show(src, p), owner[p], k))
            owner[p] = k
    for w in warnings:
        print('warning: ' + w, file=sys.stderr)
    if errors:
        for e in errors:
            print('error: ' + e, file=sys.stderr)
        return 1

    # 3. apply: new value = track B's value + move (rounded to 6 decimals, so a difference changes by -move to 1e-6)
    order = [r['key'] for r in rt['rows'] if r['key'] in moves] + [k for k in moves if k not in rows]
    out = copy.deepcopy(src)
    lines = []
    for k in order:
        mv = moves[k]
        unit = rows.get(k, {}).get('unit') or ('dB' if k.endswith('_db') else '')
        for p in F[k]:
            old = get(src, p)
            new = round(old + mv, 6)
            put(out, p, new)
            lines.append((k, '%+.4f' % mv, unit, show(src, p), '%.3f' % old, '%.4f' % new))
    title = ('Reference targets for analyze.py: track B moved toward the Mama Told Ya catalogue '
             '(label rule of the MTY study applied to %s)' % os.path.basename(a.targets))
    if kept or given:
        title += '; %d rule moves left at track B, %d moves given by hand' % (len(kept), len(given))
    out['meta']['title'] = title
    out['meta']['label_rule'] = {'source': a.rule_table, 'moves': {k: moves[k] for k in order}}
    if kept:
        out['meta']['label_rule']['kept_at_track_b'] = kept
    if given:
        out['meta']['label_rule']['not_from_rule_table'] = given

    # 4. nothing else may change
    moved = set(owner)
    before = dict(leaves(src)); after = dict(leaves(out))
    bad = [p for p in before if p not in after]
    bad += [p for p in after if p not in before and p[:2] != ('meta', 'label_rule')]
    bad += [p for p in before if p in after and before[p] != after[p] and p not in moved and p != ('meta', 'title')]
    bad += [p for p in moved if before[p] == after[p] and moves[owner[p]] != 0]
    if bad:
        print('error: unexpected change at ' + ', '.join(map(str, bad[:10])), file=sys.stderr)
        return 1

    with open(a.out, 'w') as f:
        json.dump(out, f, indent=1)
        f.write('\n')
    w = [max(len(str(l[c])) for l in lines + [('key', 'move', 'unit', 'field', 'track B', 'new')]) for c in range(6)]
    for l in [('key', 'move', 'unit', 'field', 'track B', 'new')] + lines:
        print('  '.join(str(l[c]).ljust(w[c]) if c in (0, 2, 3) else str(l[c]).rjust(w[c]) for c in range(6)).rstrip())
    if kept:
        print('left at track B (--keep): ' + ', '.join('%s (rule %+.4f)' % kv for kv in kept.items()))
    print('wrote %s: %d metrics moved, %d fields changed; every other field identical to %s' % (a.out, len(moves), len(moved), a.targets))
    return 0


if __name__ == '__main__':
    sys.exit(main())
