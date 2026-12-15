"""Versioned reference-duration experiment; does not modify primary CDR products."""
import hashlib
import json
import math
from pathlib import Path
import numpy as np

# Candidate minima, not ecological quality thresholds. All comparisons below
# use the intersection of these eligibility masks and the original mask.
WINDOWS = [
    dict(id='ref_1990_1994', start=1990, end=1994, min_obs=4),
    dict(id='ref_1990_1999', start=1990, end=1999, min_obs=6),
    dict(id='ref_1990_2004', start=1990, end=2004, min_obs=10),
    dict(id='baseline', start=1990, end=2013, min_obs=15),
]
EVALUATION = [2014, 2024]
VERSION = hashlib.sha256(json.dumps(dict(schema=2,windows=WINDOWS,evaluation=EVALUATION,common_support='intersection of all windows and original eligibility',water='frozen original',min_c=.5,min_eval=7),sort_keys=True).encode()).hexdigest()[:16]

def average(a):
    good=np.isfinite(a)
    n=good.sum(axis=0)
    s=np.where(good,a,0).sum(axis=0,dtype=np.float64)
    return np.divide(s,n,out=np.full(s.shape,np.nan),where=n>0)

def evaluate(m, years):
    """Reuse already downloaded condition observations, with no additional EE requests."""
    y=np.asarray(years); c=np.asarray(m['C'],dtype=np.float64)
    if c.ndim!=3 or len(y)!=len(c) or len(set(y))!=len(y): raise ValueError('Unaligned reference inputs')
    e=(y>=EVALUATION[0])&(y<=EVALUATION[1])
    nE=np.isfinite(c[e]).sum(axis=0)
    water=m['water']
    support=np.isfinite(water)&(water>=0)&(water<.9)&(nE>=7)
    refs={}; masks={}; common=m['eligible'].copy()
    for p in WINDOWS:
        h=(y>=p['start'])&(y<=p['end'])
        r=average(c[h]); ok=support&(np.isfinite(c[h]).sum(axis=0)>=p['min_obs'])&(r>=.5)
        refs[p['id']]=r; masks[p['id']]=ok; common &= ok
    if not np.array_equal(masks['baseline'],m['eligible']) or not np.allclose(refs['baseline'],m['C0'],equal_nan=True,atol=1e-12,rtol=0):
        raise ValueError('Reference-study baseline differs from primary model')
    n=int(common.sum()); cc=c[:,common]
    baseline=refs['baseline'][common]
    base_r=np.clip(cc[e]/baseline,0,1)
    base_re=average(base_r)
    if not np.allclose(base_re,m['RE'][common],equal_nan=True,atol=1e-12,rtol=0): raise ValueError('Baseline resistance mismatch')
    rows={}
    for p in WINDOWS:
        key=p['id']; r=refs[key][common]
        d=np.minimum(r,np.maximum(0,r-cc)); ratio=(r-d)/r
        if not np.allclose(ratio,np.clip(cc/r,0,1),equal_nan=True,atol=1e-12,rtol=0):
            raise ValueError('Equivalent resistance formulation disagrees for '+key)
        if np.any(np.isfinite(ratio)&((ratio<0)|(ratio>1))) or np.any(np.isfinite(d)&((d<0)|(d>r))):
            raise ValueError('CDR bounds violated for '+key)
        re=average(ratio[e]); delta=re-base_re
        good=np.isfinite(cc); eval_good=good[e]
        annual={}
        for i,year in enumerate(y):
            valid=good[i]; x=cc[i,valid]; ref=r[valid]
            annual[str(int(year))]=dict(count=int(valid.sum()),sum_C=float(x.sum()),sum_R=float(ratio[i,valid].sum()),sum_D=float(d[i,valid].sum()),sum_signed_C_delta=float((x-ref).sum()),saturated=int((x>=ref).sum()))
        rows[key]=dict(eligible=int(masks[key].sum()),gained=int((masks[key]&~m['eligible']).sum()),lost=int((m['eligible']&~masks[key]).sum()),
                       sum_C0=float(r.sum()),sum_RE=float(re.sum()),sum_delta_RE=float(delta.sum()),sum_abs_delta_RE=float(np.abs(delta).sum()),
                       eval_observations=int(eval_good.sum()),eval_saturated=int(((cc[e]>=r)&eval_good).sum()),annual=annual)
    return dict(version=VERSION,common_pixels=n,baseline_eligible=int(m['eligible'].sum()),scenarios=rows)

def publish(base, plan, done, method_id):
    base=Path(base); base.mkdir(parents=True,exist_ok=True)
    tiles={k:v['reference_study'] for k,v in done.items() if v.get('reference_study',{}).get('version')==VERSION}
    n=sum(t['common_pixels'] for t in tiles.values())
    def combine(entries):
        count=sum(t['common_pixels'] for t in entries)
        out=[]
        for p in WINDOWS:
            key=p['id']; rr=[t['scenarios'][key] for t in entries]
            def total(k): return sum(r[k] for r in rr)
            annual=[]
            for year in range(1990,2025):
                yy=[r['annual'][str(year)] for r in rr]
                nn=sum(a['count'] for a in yy)
                annual.append(dict(year=year,count=nn,**{k:sum(a['sum_'+k] for a in yy)/nn if nn else None for k in ('C','R','D','signed_C_delta')},saturated_fraction=sum(a['saturated'] for a in yy)/nn if nn else None))
            obs=total('eval_observations')
            out.append(dict(**p,eligible_pixels=total('eligible'),gained_pixels=total('gained'),lost_pixels=total('lost'),common_pixels=count,
                            mean_C0=total('sum_C0')/count if count else None,mean_RE=total('sum_RE')/count if count else None,
                            mean_delta_RE=total('sum_delta_RE')/count if count else None,mean_abs_delta_RE=total('sum_abs_delta_RE')/count if count else None,
                            saturation_fraction=total('eval_saturated')/obs if obs else None,evaluation_pixel_years=obs,annual=annual))
        return out
    # Compact regional and tile results: the same intersection is used for all four scenarios.
    result=dict(method_id=method_id,version=VERSION,windows=WINDOWS,evaluation=EVALUATION,tiles_analyzed=len(tiles),tiles_total=len(plan),
                tiles_cdr_completed=len(done),common_pixels=n,baseline_eligible=sum(t['baseline_eligible'] for t in tiles.values()),
                complete=len(tiles)==len(plan),comparison_note='All four windows share the intersection of eligible pixels. Original water screening, weights and evaluation observation requirement held fixed; reference minimum observations differ by window. Means over 2014–2024 are pixel-weighted temporal means; annual means use valid common-support pixel-years. Annual values within or before a reference window are retrospective diagnostics, not prospective event assessments.',
                results=combine(list(tiles.values())),tiles={k:dict(common_pixels=t['common_pixels'],baseline_eligible=t['baseline_eligible'],raster_url=t.get('raster_url'),raster_digest=t.get('raster_digest'),results=combine([t])) for k,t in tiles.items()})
    path=base/'reference-study.json';tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(result,allow_nan=False,separators=(',',':')),encoding='utf-8');tmp.replace(path)
    print('Reference-duration study: '+str(len(tiles))+'/'+str(len(plan))+' tiles, '+str(n)+' common pixels',flush=True)

def tests(model, years):
    a=np.full((len(years),1,3),.8); b=a.copy(); water=np.array([[0.,0.,0.]])
    a[10:24,0,0]=b[10:24,0,0]=.6
    a[24:,0,0]=b[24:,0,0]=.7
    a[:3,0,1]=b[:3,0,1]=np.nan
    a[24:,0,2]=b[24:,0,2]=.9
    m=model(a,b,water,years)
    r=evaluate(m,years)
    assert r['common_pixels']==2 and r['baseline_eligible']==3
    rows=r['scenarios']
    assert rows['ref_1990_1994']['sum_RE'] < rows['baseline']['sum_RE']
    assert abs(rows['baseline']['sum_delta_RE'])<1e-12
    assert rows['ref_1990_1994']['lost']==1
    assert rows['ref_1990_1994']['annual']['2024']['saturated']==1
    assert rows['ref_1990_1994']['annual']['2024']['count']==2
    # Negative and above-reference observations retain C while D/R saturate.
    a=np.full((len(years),1,2),.8); b=a.copy()
    a[-1,0,0]=b[-1,0,0]=-.2
    a[-1,0,1]=b[-1,0,1]=.9
    t=evaluate(model(a,b,np.zeros((1,2)),years),years)
    for row in t['scenarios'].values():
        q=row['annual']['2024']
        assert q['count']==2 and q['saturated']==1
        assert np.isclose(q['sum_R'],1) and np.isclose(q['sum_D'],.8)
        assert np.isclose(q['sum_C'],.7)
    print('Reference-duration self-tests passed: shorter baseline response, shared eligibility, saturation, negative condition preservation, primary model agreement.',flush=True)
