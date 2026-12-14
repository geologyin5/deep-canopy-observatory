"""Build static monthly precipitation, anomalies and SPI from the ERA5 archive."""
import calendar, json, math, sys
from pathlib import Path
from datetime import date
import numpy as np
from scipy.stats import gamma, norm

ROOT = Path('data/regional/maps')
OUT = Path(sys.argv[1] if len(sys.argv)>1 else 'data/drought')
N = 80
SCALES = (1,3,6,12)
BASE = range(1991,2021)

def load(p): return json.loads(p.read_text(encoding='utf-8'))
def write(p,obj): p.write_text(json.dumps(obj,separators=(',',':'),allow_nan=False),encoding='utf-8')
def serial(y,m): return y*12+m-1
def label(k): return f'{k//12:04d}-{k%12+1:02d}'
def vec(v, digits=2): return [round(float(x),digits) if math.isfinite(x) else None for x in v]

def main():
    meta=load(ROOT/'index.json'); grid=load(ROOT/'grid.geojson')
    if meta['cell_count']!=N or sorted(f['properties']['cell_index'] for f in grid['features'])!=list(range(N)): raise ValueError('Unexpected grid')
    daily={}
    for entry in meta['years']:
        a=load(ROOT/entry['file']); y=entry['year']
        if a['year']!=y or len(a['dates'])!=len(a['values']): raise ValueError('Annual archive mismatch')
        for day,values in zip(a['dates'],a['values']):
            d=date.fromisoformat(day); v=np.asarray(values,dtype=float)
            if d.year!=y or d in daily or v.shape!=(N,) or not np.isfinite(v).all() or (v<0).any(): raise ValueError(f'Invalid daily grid {day}')
            daily[d]=v
    monthly={}
    for y,m in sorted({(d.year,d.month) for d in daily}):
        days=[date(y,m,d) for d in range(1,calendar.monthrange(y,m)[1]+1)]
        if all(d in daily for d in days): monthly[serial(y,m)]=np.sum([daily[d] for d in days],axis=0)
    if not monthly: raise ValueError('No complete months')
    full_base=sum(all(serial(y,m) in monthly for m in range(1,13)) for y in BASE)
    OUT.mkdir(parents=True,exist_ok=True)
    write(OUT/'grid.geojson',grid)
    records={k:{} for k in monthly}; readiness={}
    for scale in SCALES:
        accum={k:np.sum([monthly[j] for j in range(k-scale+1,k+1)],axis=0) for k in monthly if all(j in monthly for j in range(k-scale+1,k+1))}
        ready=all(serial(y,m) in accum for y in BASE for m in range(1,13))
        readiness[str(scale)]=ready
        fits={}; normals={}
        if ready:
            for m in range(1,13):
                sample=np.array([accum[serial(y,m)] for y in BASE]); normals[m]=sample.mean(axis=0)
                params=[]
                for i in range(N):
                    x=sample[:,i]; pos=x[x>0]; q=1-len(pos)/len(x)
                    if len(pos)<20 or np.ptp(pos)<1e-9: params.append(None); continue
                    try:
                        shape,_,theta=gamma.fit(pos,floc=0)
                        params.append((shape,theta,q) if np.isfinite([shape,theta,q]).all() and shape>0 and theta>0 else None)
                    except (ValueError,RuntimeError,FloatingPointError): params.append(None)
                fits[m]=params
        for k,a in accum.items():
            rec={'total':vec(a)}
            if ready:
                m=k%12+1; normal=normals[m]; delta=a-normal
                rec['normal']=vec(normal); rec['anomaly']=vec(delta)
                rec['percent']=vec(np.divide(delta*100,normal,out=np.full(N,np.nan),where=normal>0))
                params=np.array([p if p is not None else (np.nan,np.nan,np.nan) for p in fits[m]])
                shape,theta,q=params.T
                prob=np.where(a==0,q/2,q+(1-q)*gamma.cdf(a,shape,scale=theta))
                rec['spi']=vec(norm.ppf(np.clip(prob,1e-10,1-1e-10)),3)
            records[k][str(scale)]=rec
    years=[]
    for y in sorted({k//12 for k in records}):
        data={label(k):r for k,r in sorted(records.items()) if k//12==y}; file=f'monthly_{y}.json'
        write(OUT/file,data); years.append({'year':y,'file':file,'months':list(data)})
    write(OUT/'index.json',{'source':meta['source'],'baseline':'1991–2020','baseline_complete_years':full_base,'baseline_target_years':30,'spi_ready':readiness,'cell_count':N,'years':years,'latest_complete_month':label(max(monthly)),'latest_daily_date':meta['latest_date'],'method':'Gamma maximum likelihood, calendar-month-specific, positive samples; zero probability mass, midpoint for zero; normal inverse CDF; at least 20 positive values; 30 complete baseline years at each scale.'})
    print(f'{len(monthly)} complete months; baseline {full_base}/30 years; SPI ready: {readiness}')
if __name__=='__main__': main()
