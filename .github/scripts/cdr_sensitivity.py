"""One-at-a-time CDR sensitivity, independent of baseline checkpoint metrics."""
import csv, hashlib, json
from pathlib import Path
import numpy as np

DEFAULT = dict(weight=.6, ref_start=1990, ref_end=2013, min_ref=15, min_eval=7, min_c=.5, max_water=.9)
SCENARIOS = [('baseline', {})] + [(f'ndvi_weight_{w}', {'weight':w}) for w in (.4,.5,.7,.8)] + [
    ('reference_condition_0.4',{'min_c':.4}),('reference_condition_0.6',{'min_c':.6}),
    ('reference_observations_12',{'min_ref':12}),('reference_observations_18',{'min_ref':18}),
    ('evaluation_observations_6',{'min_eval':6}),('evaluation_observations_8',{'min_eval':8}),
    ('water_max_0.8',{'max_water':.8}),('water_max_0.95',{'max_water':.95}),
    ('reference_1990_2009',{'ref_end':2009}),('reference_1995_2013',{'ref_start':1995})]
CONFIG = {name:{**DEFAULT,**changes} for name,changes in SCENARIOS}
VERSION = hashlib.sha256(json.dumps({'version':1,'scenarios':CONFIG,'evaluation':[2014,2024]},sort_keys=True).encode()).hexdigest()[:16]

def avg(a):
    good=np.isfinite(a); count=good.sum(axis=0); total=np.where(good,a,0).sum(axis=0,dtype=np.float64)
    return np.divide(total,count,out=np.full(total.shape,np.nan),where=count>0)

def scenario(a,b,water,years,p):
    h=(years>=p['ref_start'])&(years<=p['ref_end']); e=(years>=2014)&(years<=2024)
    c=p['weight']*a+(1-p['weight'])*b
    c0=avg(c[h]); nH=np.isfinite(c[h]).sum(axis=0); nE=np.isfinite(c[e]).sum(axis=0)
    eligible=np.isfinite(water)&(water>=0)&(water<p['max_water'])&(nH>=p['min_ref'])&(nE>=p['min_eval'])&(c0>=p['min_c'])
    safe=np.where(eligible,c0,np.nan)
    re=avg(np.clip(c[e]/safe,0,1))
    return eligible,re

def evaluate(ndvi,nbr,water,years,baseline):
    a=np.asarray(ndvi,dtype=np.float64); b=np.asarray(nbr,dtype=np.float64); w=np.asarray(water,dtype=np.float64); ys=np.asarray(years)
    if a.ndim!=3 or a.shape!=b.shape or a.shape[1:]!=w.shape or len(ys)!=len(a): raise ValueError('Unaligned sensitivity inputs')
    valid=np.isfinite(a)&np.isfinite(b)&(abs(a)<=1)&(abs(b)<=1)
    a=np.where(valid,a,np.nan); b=np.where(valid,b,np.nan)
    ok0=baseline['eligible']; r0=baseline['RE']; rows={}
    for name,p in CONFIG.items():
        ok,r=scenario(a,b,w,ys,p)
        if name=='baseline':
            if not np.array_equal(ok,ok0) or not np.allclose(r,r0,equal_nan=True,atol=1e-12,rtol=0): raise ValueError('Sensitivity baseline differs from primary CDR calculation')
        both=ok&ok0; delta=r[both]-r0[both]; absdelta=np.abs(delta)
        rows[name]={'eligible':int(ok.sum()),'baseline_eligible':int(ok0.sum()),'common':int(both.sum()),'gained':int((ok&~ok0).sum()),'lost':int((ok0&~ok).sum()),'sum_r':float(r[ok].sum()),'sum_delta':float(delta.sum()),'sum_abs_delta':float(absdelta.sum()),'within_005':int((absdelta<=.05+1e-12).sum())}
    return {'version':VERSION,'scenarios':rows}

def publish(base,mode,plan,done,method_id):
    rows=[v['sensitivity']['scenarios'] for v in done.values() if v.get('sensitivity',{}).get('version')==VERSION]
    fields=['scenario','eligible_pixels','eligible_km2','mean_resistance','common_pixels','gained_pixels','lost_pixels','mean_signed_delta','mean_absolute_delta','fraction_abs_delta_le_005']
    out=[]
    for name in CONFIG:
        vals=[r[name] for r in rows]; s={k:sum(v[k] for v in vals) for k in ['eligible','baseline_eligible','common','gained','lost','sum_r','sum_delta','sum_abs_delta','within_005']}; n=s['eligible']; m=s['common']
        out.append(dict(scenario=name,eligible_pixels=n,eligible_km2=n*.0009,mean_resistance=s['sum_r']/n if n else None,common_pixels=m,gained_pixels=s['gained'],lost_pixels=s['lost'],mean_signed_delta=s['sum_delta']/m if m else None,mean_absolute_delta=s['sum_abs_delta']/m if m else None,fraction_abs_delta_le_005=s['within_005']/m if m else None))
    result=dict(mode=mode,method_id=method_id,sensitivity_version=VERSION,status='Exploratory reconstruction; one-at-a-time scenarios, not a replication of poster sensitivity tests.',tiles_analyzed=len(rows),tiles_total=len(plan),tiles_cdr_completed=len(done),complete=len(rows)==len(plan),evaluation=[2014,2024],water_note='Water frequency is held at 1990–2013 for all reference-period variants.',comparison_note='Changes in R are computed only on common eligible pixels; gained/lost pixels are reported separately. Each scenario is averaged by pixel, not tile.',scenarios=CONFIG,results=out)
    base=Path(base);base.mkdir(parents=True,exist_ok=True);p=base/'sensitivity.json'; tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(result,allow_nan=False,indent=2),encoding='utf-8');tmp.replace(p)
    with (base/'sensitivity.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(out)
    print(f'{mode}: sensitivity completed for {len(rows)}/{len(plan)} tiles',flush=True)

def tests(model,years):
    a=np.full((len(years),1,4),.8);b=a.copy();water=np.array([[0,.85,0,np.nan]])
    a[-1,0,0]=.4;b[-1,0,0]=.8;a[:,0,2]=b[:,0,2]=.45
    m=model(a,b,water,years);out=evaluate(a,b,water,years,m)['scenarios']
    assert out['baseline']['eligible']==2 and out['baseline']['sum_abs_delta']==0
    assert out['water_max_0.8']['lost']==1 and out['reference_condition_0.4']['gained']==1
    assert out['ndvi_weight_0.8']['sum_delta']<0 and out['ndvi_weight_0.4']['sum_delta']>0
    assert out['baseline']['common']==2 and out['baseline']['within_005']==2
    print('Sensitivity self-tests passed: baseline agreement, common support, gained/lost eligibility, weight response.',flush=True)
