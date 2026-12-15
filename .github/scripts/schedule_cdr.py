"""Schedule annual and quarterly experimental CDR monitoring without altering its method.
Uses the existing monitor_cdr.py collector and its immutable per-period checkpoints.
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path


def eligible_periods(today, period_dates):
    """Enumerate all supported periods whose exclusive end is >=45 days old."""
    if today.year > 2099:
        raise ValueError('Extend the existing monitor date validator beyond 2099 first')
    out = []
    for year in range(2025, today.year + 1):
        for name in [str(year), *(f'{year}-Q{q}' for q in range(1, 5))]:
            try:
                period, start, end = period_dates(name, today)
            except ValueError:
                continue
            out.append((period, start, end))
    return out


def choose_period(periods, refs, progress):
    """Least completed available tiles first; most recent period wins a tie.

    A period whose current reference coverage is complete is not scheduled.
    A newly archived historical tile makes older periods eligible again.
    """
    candidates = []
    for period, start, end in periods:
        done = set(progress.get(period, ())) & refs
        if refs - done:
            candidates.append((len(done), -dt.date.fromisoformat(end).toordinal(),
                               0 if '-Q' not in period else 1, period))
    return min(candidates)[-1] if candidates else None


def load_progress(root, periods, method_id, version, min_obs, planned):
    progress = {}
    for period, start, end in periods:
        base = root / period
        path = base / 'checkpoint.json'
        if not path.exists():
            if (base / 'summary.json').exists():
                raise ValueError(f'{period}: summary exists but checkpoint is missing; recover checkpoint before continuing')
            continue
        state = json.loads(path.read_text())
        expected = dict(period=period, start=start, end_exclusive=end,
                        method_id=method_id, monitor_version=version,
                        minimum_observations=min_obs)
        if any(state.get(k) != v for k, v in expected.items()):
            raise ValueError(f'{period}: monitoring configuration mismatch')
        done = state['tiles']
        if not isinstance(done, dict) or set(done) - planned:
            raise ValueError(f'{period}: unexpected checkpoint tiles')
        progress[period] = set(done)
    return progress


def tests(period_dates):
    date = dt.date(2026, 12, 14)
    periods = eligible_periods(date, period_dates)
    names = {p[0] for p in periods}
    assert names == {'2025','2025-Q1','2025-Q2','2025-Q3','2025-Q4',
                     '2026-Q1','2026-Q2','2026-Q3'}
    assert '2026' not in {p[0] for p in eligible_periods(dt.date(2027,2,14), period_dates)}
    assert {'2026','2026-Q4'} <= {p[0] for p in eligible_periods(dt.date(2027,2,15), period_dates)}
    assert '2027-Q1' not in {p[0] for p in eligible_periods(dt.date(2027,5,15), period_dates)}
    assert '2027-Q1' in {p[0] for p in eligible_periods(dt.date(2027,5,16), period_dates)}
    assert '2028-Q1' in {p[0] for p in eligible_periods(dt.date(2028,5,16), period_dates)}
    refs = {'a','b','c','d'}
    progress = {'2025':{'a'},'2026-Q3':{'a'}}
    assert choose_period(periods, refs, progress) == '2026-Q2'
    # Simulate one tile per selection; all periods must eventually cover all references.
    for _ in range(len(periods)*len(refs)):
        p = choose_period(periods, refs, progress)
        if p is None: break
        done = progress.setdefault(p,set())
        done.add(sorted(refs-done)[0])
    assert choose_period(periods, refs, progress) is None
    # Newly archived reference reopens all previously caught-up periods.
    refs.add('e')
    assert choose_period(periods, refs, progress) == '2026-Q3'
    assert choose_period(periods, set(), progress) is None
    print('Scheduler tests passed: period discovery, year rollover, buffer boundaries, fairness, resume and no-work behavior.', flush=True)


def run_auto(monitor, max_tiles):
    core, archive = monitor.core, monitor.archive
    today = dt.datetime.now(dt.timezone.utc).date()
    periods = eligible_periods(today, monitor.period_dates)
    planned = {t['id'] for t in core.tiles()}
    path = core.ROOT / 'region' / 'checkpoint.json'
    if not path.exists():
        print('No regional historical checkpoint yet; nothing to monitor.'); return
    historical = json.loads(path.read_text())
    if historical['method_id'] != core.METHOD_ID or set(historical['tiles']) - planned:
        raise ValueError('Historical method or tile plan mismatch')
    if not historical['tiles']:
        print('No completed historical reference tiles yet.'); return
    gh = archive.GitHub()
    # A release is not created here; historical archival is a separate workflow.
    response = gh.s.get(gh.base+'/releases/tags/cdr-rasters-'+core.METHOD_ID, timeout=(15,60))
    if response.status_code == 404:
        print('Reference release is not available yet; run Archive CDR Regional Rasters.'); return
    if response.status_code != 200:
        raise RuntimeError(f'Reference release lookup HTTP {response.status_code}')
    assets = gh.assets(response.json())
    refs = {tid for tid in historical['tiles']
            if re.fullmatch(r'sha256:[0-9a-f]{64}', assets.get(tid+'_summary.tif',{}).get('digest') or '')}
    progress = load_progress(monitor.ROOT, periods, core.METHOD_ID, monitor.VERSION, monitor.MIN_OBS, planned)
    # Previously used reference tiles must not vanish silently.
    for p, done in progress.items():
        if done - refs:
            raise ValueError(f'{p}: previously used reference assets are missing; recover before resuming')
    print(f'{len(periods)} eligible periods; {len(refs)}/{len(planned)} archived reference tiles.', flush=True)
    p = choose_period(periods, refs, progress)
    if p is None:
        print('All eligible periods are caught up to the available reference archive; no Landsat requests needed.', flush=True); return
    print(f'Selected {p}: {len(progress.get(p,set()) & refs)}/{len(refs)} available tiles complete.', flush=True)
    # Existing collector revalidates reference digest, output raster and method.
    monitor.main(p, max_tiles)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--period', default='auto')
    parser.add_argument('--max-tiles', type=int, default=1, choices=[1,2,4])
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    import monitor_cdr as monitor
    tests(monitor.period_dates)
    monitor.tests()
    if args.self_test: return
    if args.period == 'auto':
        run_auto(monitor, args.max_tiles)
    else:
        monitor.main(args.period, args.max_tiles)

if __name__ == '__main__':
    main()
