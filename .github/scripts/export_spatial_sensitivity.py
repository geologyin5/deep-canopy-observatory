"""Publish spatial sensitivity summaries from completed CDR checkpoints.

No Earth Engine calls or new scientific calculations. Pairwise common support
and the all-window reference-duration intersection are separate families.
"""
import argparse
import json
import math
from pathlib import Path

def read(p):
    return json.loads(p.read_text(encoding='utf-8'))

def ratio(a,b):
    return a/b if b else None

def count(v):
    if not isinstance(v,int) or v<0: raise ValueError('Invalid pixel count')
    return v

def metrics(r, pixels, baseline, family):
    n=count(r['eligible']); m=count(r['common']); g=count(r['gained']); l=count(r['lost'])
    if n!=baseline+g-l or max(n,baseline)>pixels or m>min(n,baseline):
        raise ValueError('Inconsistent sensitivity counts')
    if family=='pairwise' and (m!=n-g or m!=baseline-l):
        raise ValueError('Pairwise support mismatch')
    signed=ratio(r['sum_delta'],m); absolute=ratio(r['sum_abs_delta'],m)
    if signed is not None and (not math.isfinite(signed) or not math.isfinite(absolute) or absolute>1+1e-9 or abs(signed)>absolute+1e-9):
        raise ValueError('Invalid resistance differences')
    return dict(eligible_pixels=n,baseline_eligible_pixels=baseline,common_pixels=m,
                gained_pixels=g,lost_pixels=l,net_pixels=g-l,
                gained_km2=g*.0009,lost_km2=l*.0009,net_km2=(g-l)*.0009,
                eligible_fraction=ratio(n,pixels),common_fraction=ratio(m,baseline),
                mean_resistance=ratio(r['sum_r'],n) if family=='pairwise' else ratio(r['sum_r'],m),
                mean_signed_delta=signed,mean_absolute_delta=absolute,
                fraction_abs_delta_le_005=ratio(r['within_005'],m) if 'within_005' in r else None)

def build(root,out):
    cp=read(root/'checkpoint.json'); sm=read(root/'summary.json')
    sen=read(root/'sensitivity.json'); geo=read(root/'tiles.geojson')
    mid=cp['method_id']
    if sm['method_id']!=mid or sen['method_id']!=mid:raise ValueError('Method mismatch')
    scenarios=sen['scenarios']; version=sen['sensitivity_version']
    reference=None
    if (root/'reference-study.json').exists():
        d=read(root/'reference-study.json')
        if d['method_id']==mid:reference=d
    configs=[dict(id=k,family='pairwise',config=v,version=version) for k,v in scenarios.items()]
    if reference:
        for p in reference['windows']:
            configs.append(dict(id='duration:'+p['id'],family='duration',config=p,version=reference['version']))
    features=[]; totals={c['id']:[] for c in configs}
    seen=set()
    for f in geo['features']:
        tid=f['properties']['tile_id']
        if tid in seen or tid not in cp['tiles']:raise ValueError('Geometry/checkpoint mismatch')
        seen.add(tid); t=cp['tiles'][tid]; pixels=count(t['metrics']['pixels']); baseline=count(t['metrics']['eligible_pixels'])
        results={}; s=t.get('sensitivity',{})
        if s.get('version')==version:
            for k in scenarios:
                r=s['scenarios'][k]
                if r['baseline_eligible']!=baseline:raise ValueError('Baseline eligibility mismatch')
                v=metrics(r,pixels,baseline,'pairwise');results[k]=v;totals[k].append(v)
        if reference and tid in reference['tiles']:
            r=reference['tiles'][tid]; m=count(r['common_pixels'])
            if r['baseline_eligible']!=baseline:raise ValueError('Reference eligibility mismatch')
            for row in r['results']:
                k='duration:'+row['id']
                if k not in totals or row['common_pixels']!=m:raise ValueError('Reference support mismatch')
                raw=dict(eligible=row['eligible_pixels'],common=m,gained=row['gained_pixels'],lost=row['lost_pixels'],
                         sum_r=(row['mean_RE'] or 0)*m,sum_delta=(row['mean_delta_RE'] or 0)*m,sum_abs_delta=(row['mean_abs_delta_RE'] or 0)*m)
                v=metrics(raw,pixels,baseline,'duration');results[k]=v;totals[k].append(v)
        features.append(dict(type='Feature',geometry=f['geometry'],properties=dict(tile_id=tid,pixels=pixels,baseline_eligible_pixels=baseline,scenarios=results)))
    if seen!=set(cp['tiles']):raise ValueError('Missing tile geometry')
    for c in configs:
        a=totals[c['id']]; c['tiles_analyzed']=len(a)
        c['common_pixels']=sum(r['common_pixels'] for r in a)
    result=dict(method_id=mid,evaluation=sen['evaluation'],tiles_total=sen['tiles_total'],tiles_completed=len(seen),scenarios=configs,features=features,type='FeatureCollection',
                note='Pairwise scenarios compare each variant to the original on their common eligible pixels. Duration scenarios compare all windows on the all-window intersection; gained/lost eligibility still refers to the original mask. Evaluation resistance is a temporal mean per pixel, then a spatial mean. No interpolation.')
    out.parent.mkdir(parents=True,exist_ok=True)
    tmp=out.with_suffix('.tmp');tmp.write_text(json.dumps(result,allow_nan=False,separators=(',',':')),encoding='utf-8');tmp.replace(out)
    print('Spatial sensitivity:',len(features),'tiles;',len(configs),'scenarios.')

def tests():
    v=metrics(dict(eligible=9,common=8,gained=1,lost=2,sum_r=8,sum_delta=-.4,sum_abs_delta=.8,within_005=4),12,10,'pairwise')
    assert v['mean_signed_delta']==-.05 and v['mean_absolute_delta']==.1 and v['net_pixels']==-1 and v['fraction_abs_delta_le_005']==.5
    d=metrics(dict(eligible=9,common=5,gained=1,lost=2,sum_r=4,sum_delta=0,sum_abs_delta=.5),12,10,'duration')
    assert d['mean_resistance']==.8 and d['common_fraction']==.5
    z=metrics(dict(eligible=0,common=0,gained=0,lost=10,sum_r=0,sum_delta=0,sum_abs_delta=0,within_005=0),12,10,'pairwise')
    assert z['mean_signed_delta'] is None and z['mean_resistance'] is None
    print('Spatial sensitivity self-tests passed.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('output',nargs='?',default='public/data/cdr/spatial/sensitivity.json');p.add_argument('--self-test',action='store_true');a=p.parse_args()
    if a.self_test:tests()
    else:build(Path('data/cdr/region'),Path(a.output))
