"""Post-2024 experimental CDR monitoring on frozen reconstructed reference pixels."""
import argparse, csv, datetime as dt, json, math, os, re
from pathlib import Path
import numpy as np
import rasterio
from rasterio.io import MemoryFile
from affine import Affine
import calculate_cdr as core
import archive_cdr_rasters as archive

ROOT=Path('data/cdr/monitoring')
VERSION='monitor-v1'
BANDS=('NDVI','NBR','observations','C','D','R','eligible')
MIN_OBS=1
LAG=45


def period_dates(period, today=None):
    today=today or dt.datetime.now(dt.timezone.utc).date()
    if period=='latest-quarter':
        cutoff=today-dt.timedelta(days=LAG)
        q=(cutoff.month-1)//3+1
        y=cutoff.year
        if q==1: y,q=y-1,4
        else: q-=1
        period=f'{y}-Q{q}'
    m=re.fullmatch(r'(20\d\d)(?:-Q([1-4]))?',period)
    if not m or int(m[1])<2025: raise ValueError('Use 2025 or later, YYYY or YYYY-Q1…Q4')
    y=int(m[1]); q=int(m[2]) if m[2] else None
    start=dt.date(y,(q-1)*3+1 if q else 1,1)
    end=dt.date(y,3*q+1,1) if q and q<4 else dt.date(y+1,1,1)
    if end>today-dt.timedelta(days=LAG): raise ValueError('Period must end at least 45 days ago (ingestion buffer, not completeness guarantee)')
    return period,start.isoformat(),end.isoformat()


def calculate(ndvi,nbr,obs,ref,eligible):
    a,b,n,ref=np.broadcast_arrays(np.asarray(ndvi,float),np.asarray(nbr,float),np.asarray(obs,float),np.asarray(ref,float))
    eligible=np.asarray(eligible,bool)
    if eligible.shape!=a.shape: raise ValueError('Eligibility shape mismatch')
    if np.any(eligible & (~np.isfinite(ref)|(ref<.5)|(ref>1.000001))): raise ValueError('Invalid eligible reference')
    if np.any(~np.isfinite(n)|(n<0)|(n!=np.floor(n))): raise ValueError('Invalid observation counts')
    valid=eligible & (n>=MIN_OBS)&np.isfinite(a)&np.isfinite(b)&(abs(a)<=1)&(abs(b)<=1)
    c=np.where(valid,.6*a+.4*b,np.nan); safe=np.where(valid,ref,np.nan)
    d=np.minimum(safe,np.maximum(0,safe-c)); r=(safe-d)/safe
    if not np.allclose(r,np.clip(c/safe,0,1),equal_nan=True,atol=1e-12,rtol=0): raise ValueError('Resistance check failed')
    return np.stack([np.where(valid,a,np.nan),np.where(valid,b,np.nan),n,c,d,r,eligible.astype(float)])


def tests():
    a=np.array([.4,1,-1,.7,.8,.6]); n=np.array([3,2,1,0,3,2]); ref=np.full(6,.8); eligible=np.array([1,1,1,1,0,1],bool)
    a[-1]=np.nan; out=calculate(a,a,n,ref,eligible)
    assert np.allclose(out[5,:3],[.5,1,0]); assert np.allclose(out[4,:3],[.4,0,.8]); assert np.isnan(out[5,3:]).all()
    assert period_dates('latest-quarter',dt.date(2026,12,14))[0]=='2026-Q3'
    assert period_dates('latest-quarter',dt.date(2026,2,20))[0]=='2025-Q4'
    try: period_dates('2026-Q4',dt.date(2026,12,14))
    except ValueError: pass
    else: raise AssertionError('Incomplete quarter accepted')
    print('Monitoring self-tests passed',flush=True)


def retrieve(t,start,end):
    import ee
    region=ee.Geometry.Rectangle([t['x'],t['y']-30*t['h'],t['x']+30*t['w'],t['y']],core.CRS,False)
    def prep(im,bands,oli):
        qa=im.select('QA_PIXEL'); mask=qa.bitwiseAnd(1|2|8|16|32|128|(4 if oli else 0)).eq(0).And(im.select('QA_RADSAT').eq(0))
        sr=im.select(bands,['red','nir','swir']).multiply(.0000275).add(-.2)
        red,nir,swir=sr.select('red'),sr.select('nir'),sr.select('swir')
        mask=mask.And(sr.gte(0).reduce(ee.Reducer.min())).And(nir.add(red).gt(0)).And(nir.add(swir).gt(0))
        return nir.subtract(red).divide(nir.add(red)).rename('NDVI').addBands(nir.subtract(swir).divide(nir.add(swir)).rename('NBR')).updateMask(mask).toFloat()
    col=ee.ImageCollection([ee.Image.constant([0,0]).rename(['NDVI','NBR']).selfMask().toFloat()])
    for mission,(bands,oli) in core.SENSORS.items():
        raw=ee.ImageCollection(f'LANDSAT/{mission}/C02/T1_L2').filterBounds(region).filterDate(start,end)
        col=col.merge(raw.map(lambda im:prep(im,bands,oli)))
    obs=col.select('NDVI').count().unmask(0,False).rename('observations')
    return core.read_image(col.median().addBands(obs),list(BANDS[:3]),t)


def asset_bytes(gh,a):
    if a['size']>25_000_000: raise ValueError('Unexpected raster size')
    data=gh.request('GET',f"/releases/assets/{a['id']}",headers={'Accept':'application/octet-stream'}).content
    if len(data)!=a['size'] or archive.sha(data)!=a.get('digest'): raise ValueError('Release asset digest/size mismatch')
    return data


def read_reference(gh,asset,checkpoint,t):
    data=asset_bytes(gh,asset)
    archive.validate(asset['name'],data,checkpoint)
    with MemoryFile(data) as mem,mem.open() as ds:
        ref=ds.read(1,masked=True).astype(float).filled(np.nan)
        eligible=ds.read(5)==1
    if int(eligible.sum())!=checkpoint['tiles'][t['id']]['metrics']['eligible_pixels']: raise ValueError('Reference eligible count differs from checkpoint')
    return ref,eligible


def encode(t,out,period,digest):
    with MemoryFile() as mem:
        with mem.open(driver='GTiff',width=t['w'],height=t['h'],count=len(BANDS),dtype='float32',crs=core.CRS,transform=Affine(*core.affine(t)),nodata=core.NODATA,compress='deflate',predictor=3) as ds:
            ds.write(np.where(np.isfinite(out),out,core.NODATA).astype('float32'))
            ds.descriptions=BANDS; ds.update_tags(method_id=core.METHOD_ID,monitor_version=VERSION,period=period,reference_digest=digest)
        return mem.read()


def decode(data,t,period,digest,eligible,ref):
    with MemoryFile(data) as mem,mem.open() as ds:
        tags=ds.tags()
        if ds.descriptions!=BANDS or ds.crs!=rasterio.crs.CRS.from_string(core.CRS) or (ds.width,ds.height)!=(t['w'],t['h']) or not ds.transform.almost_equals(Affine(*core.affine(t)),precision=1e-6) or ds.nodata!=core.NODATA or any(tags.get(k)!=v for k,v in {'method_id':core.METHOD_ID,'monitor_version':VERSION,'period':period,'reference_digest':digest}.items()):
            raise ValueError('Monitoring raster metadata mismatch')
        a=ds.read(masked=True).astype(float).filled(np.nan)
    if not np.array_equal(a[6],eligible.astype(float)): raise ValueError('Frozen eligibility mismatch')
    expected=calculate(*a[:3],ref,eligible)
    if not np.allclose(a,expected,equal_nan=True,atol=2e-7,rtol=1e-6): raise ValueError('Archived raster failed equation validation')
    return a


def row(t,a,url,digest,ref_digest):
    valid=np.isfinite(a[5]); n=int(valid.sum()); eligible=int((a[6]==1).sum())
    result={'tile_id':t['id'],'pixels':int(valid.size),'eligible_pixels':eligible,'observed_pixels':n,'pixels_ge_095':int((a[5][valid]>=.95).sum()),'raster_url':url,'raster_digest':digest,'reference_digest':ref_digest}
    for i,k in [(3,'C'),(4,'D'),(5,'R')]: result['sum_'+k]=float(a[i][valid].sum(dtype=np.float64))
    result['sum_observations']=float(a[2][valid].sum(dtype=np.float64))
    return result


def aggregate(rows):
    n=sum(r['observed_pixels'] for r in rows); eligible=sum(r['eligible_pixels'] for r in rows)
    return dict(eligible_pixels=eligible,observed_pixels=n,observed_fraction=n/eligible if eligible else None,observed_km2=n*.0009,**{'mean_'+k:sum(r['sum_'+k] for r in rows)/n if n else None for k in ('C','D','R','observations')},fraction_ge_095=sum(r['pixels_ge_095'] for r in rows)/n if n else None)


def output(base,state,checkpoint,available,release_url):
    done=state['tiles']; rows=list(done.values()); plan=core.tiles(); lookup={t['id']:t for t in plan}
    summary={k:v for k,v in state.items() if k!='tiles'}
    summary.update(aggregate(rows),tiles_done=len(done),tiles_total=len(plan),reference_tiles_available=available,historical_tiles_done=len(checkpoint['tiles']),complete=len(done)==len(plan),release_url=release_url,status='Experimental monitoring using frozen reconstructed 1990–2013 reference and 2014–2024 eligibility. Quarterly and annual results are not directly interchangeable; seasonal baseline not implemented. Valid coverage may change with period. No causal attribution.')
    core.save(base/'summary.json',summary)
    fields=['tile_id','pixels','eligible_pixels','observed_pixels','observed_fraction','mean_C','mean_D','mean_R','mean_observations','fraction_ge_095','raster_url','raster_digest','reference_digest']
    features=[]; table=[]
    for r in sorted(rows,key=lambda r:r['tile_id']):
        p={**r,**aggregate([r])}; table.append(p)
        t=lookup[r['tile_id']]; geometry=core.feature(t,{'eligible_pixels':0,'sum_R':0,'pixels':r['pixels']})['geometry']
        features.append({'type':'Feature','geometry':geometry,'properties':{k:p[k] for k in fields}})
    core.save(base/'tiles.geojson',{'type':'FeatureCollection','features':features})
    with (base/'tiles.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(table)
    index=[]
    for p in sorted(ROOT.glob('*/summary.json')):
        s=json.loads(p.read_text());index.append({k:s[k] for k in ('period','start','end_exclusive','tiles_done','tiles_total','complete')})
    core.save(ROOT/'index.json',{'method_id':core.METHOD_ID,'version':VERSION,'periods':index})
    print(f"{state['period']}: {len(done)}/{len(plan)} tiles, {summary['observed_pixels']} observed eligible pixels; mean R {summary['mean_R']}",flush=True)


def main(period,max_tiles):
    import ee
    from google.oauth2 import service_account
    period,start,end=period_dates(period)
    checkpoint=json.loads((core.ROOT/'region'/'checkpoint.json').read_text())
    if checkpoint['method_id']!=core.METHOD_ID: raise ValueError('Historical method mismatch')
    gh=archive.GitHub(); tag='cdr-rasters-'+core.METHOD_ID
    ref_release=gh.request('GET','/releases/tags/'+tag).json()
    assets=gh.assets(ref_release)
    plan=core.tiles(); known={t['id']:t for t in plan}
    refs={t['id']:assets[t['id']+'_summary.tif'] for t in plan if t['id'] in checkpoint['tiles'] and t['id']+'_summary.tif' in assets}
    if not refs: raise RuntimeError('No archived reference rasters yet; run Archive CDR Regional Rasters first')
    base=ROOT/period; path=base/'checkpoint.json'; spec={'period':period,'start':start,'end_exclusive':end,'method_id':core.METHOD_ID,'monitor_version':VERSION,'minimum_observations':MIN_OBS}
    state=json.loads(path.read_text()) if path.exists() else {**spec,'tiles':{}}
    if any(state.get(k)!=v for k,v in spec.items()): raise ValueError('Monitoring configuration changed; do not mix results')
    tag=f'cdr-monitor-{core.METHOD_ID}-{VERSION}-{period}'
    r=gh.s.get(gh.base+'/releases/tags/'+tag,timeout=(15,60))
    if r.status_code==200: release=r.json()
    elif r.status_code==404: release=gh.request('POST','/releases',json={'tag_name':tag,'target_commitish':'main','name':'Experimental CDR monitoring · '+period,'body':f'{start} to {end} (exclusive). Frozen reconstructed reference/eligibility, 30 m. Partial coverage until all tiles completed. Quarterly results are not seasonally standardized. Bands: '+', '.join(BANDS),'draft':False,'prerelease':True,'make_latest':'false'}).json()
    else: raise RuntimeError(f'Monitoring release lookup HTTP {r.status_code}')
    stored=gh.assets(release)
    for tid,v in state['tiles'].items():
        name=tid+'_monitor.tif'
        if tid not in refs or refs[tid].get('digest')!=v['reference_digest'] or stored.get(name,{}).get('digest')!=v['raster_digest']: raise ValueError('Previously archived raster or reference changed/missing: '+tid)
    todo=[tid for tid in refs if tid not in state['tiles']][:max_tiles]
    initialized=False; failures=0; completed=0
    for tid in todo:
        try:
            t=known[tid]; asset=refs[tid]; digest=asset['digest']; ref,eligible=read_reference(gh,asset,checkpoint,t); name=tid+'_monitor.tif'
            if name in stored:
                obj=stored[name]; payload=asset_bytes(gh,obj)
            else:
                if not eligible.any():
                    shape=eligible.shape; indices=np.full((2,*shape),np.nan); n=np.zeros(shape)
                    out=calculate(*indices,n,ref,eligible)
                else:
                    if not initialized:
                        info=json.loads(os.environ['GEE_CREDENTIALS']); creds=service_account.Credentials.from_service_account_info(info,scopes=['https://www.googleapis.com/auth/earthengine','https://www.googleapis.com/auth/cloud-platform']);ee.Initialize(creds,project=info['project_id']);initialized=True
                    out=calculate(*retrieve(t,start,end),ref,eligible)
                payload=encode(t,out,period,digest); decode(payload,t,period,digest,eligible,ref)
                obj=gh.upload(release,name,payload,'frozen reference '+digest)
            out=decode(payload,t,period,digest,eligible,ref)
            state['tiles'][tid]=row(t,out,obj['browser_download_url'],obj['digest'],digest);core.save(path,state);completed+=1
            print(f'{tid} archived: {state["tiles"][tid]["observed_pixels"]} observed eligible pixels',flush=True)
        except Exception as exc:
            failures+=1;print(f'{tid} failed: {core.safe_error(exc)}',flush=True);break
    if failures and not completed: raise SystemExit('No new monitoring tiles completed; previous results preserved')
    output(base,state,checkpoint,len(refs),release['html_url'])
    if failures: print('Stopped early; completed tiles preserved, failed tile will retry.',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--period',default='latest-quarter');p.add_argument('--max-tiles',type=int,default=1);p.add_argument('--self-test',action='store_true');a=p.parse_args();tests()
    if not a.self_test:
        if not 1<=a.max_tiles<=4:raise SystemExit('max-tiles must be 1–4')
        main(a.period,a.max_tiles)
