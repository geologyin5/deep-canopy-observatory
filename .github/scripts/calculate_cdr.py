"""Exploratory pixel-wise CDR reconstruction based on Sarah L Delgado's AGU poster."""
import argparse, csv, hashlib, json, math, os, re
from pathlib import Path
import numpy as np
import cdr_sensitivity as sensitivity
import cdr_reference as reference_study
import reference_rasters
import cdr_landscape

ROOT=Path('data/cdr'); CRS='EPSG:32620'; NODATA=-9999.0
X0,Y0,X1,Y1=650985,-425715,884115,-217185
W,H=(X1-X0)//30,(Y1-Y0)//30
TILE=300
EXCLUDED_YEARS=() # Two original omitted years are not yet known.
YEARS=[y for y in range(1990,2025) if y not in EXCLUDED_YEARS]
SENSORS={'LT05':(['SR_B3','SR_B4','SR_B7'],False),'LE07':(['SR_B3','SR_B4','SR_B7'],False),'LC08':(['SR_B4','SR_B5','SR_B7'],True),'LC09':(['SR_B4','SR_B5','SR_B7'],True)}
METHOD={'version':'cdr-reconstruction-v1','status':'exploratory reconstruction, not a validated reproduction','years':YEARS,'reference':[1990,2013],'evaluation':[2014,2024],'weights':[.6,.4],'minimum_reference_years':15,'minimum_evaluation_years':7,'minimum_reference_condition':.5,'water_frequency_max_exclusive':.9,'water_method':'JRC/GSW1_4/MonthlyHistory, 1990–2013: water months divided by observed months; unknown frequency excluded. Source: EC JRC/Google; Pekel et al. Nature (2016), DOI 10.1038/nature20584. Original method unknown.','spectral_method':'USGS Landsat C2 T1 L2 LT05 LE07 LC08 LC09; scaled SR; QA_PIXEL fill, dilated cloud, cloud, shadow, snow, water, OLI cirrus excluded; QA_RADSAT=0; nonnegative inputs and positive denominators; annual median of paired scene indices; no sensor harmonization. Original preprocessing not confirmed.','grid':{'crs':CRS,'resolution_m':30,'bounds':[X0,Y0,X1,Y1],'tile_pixels':TILE,'footprint':'ArcGIS bounding rectangle only; original scene footprint unavailable'},'sources':['https://developers.google.com/earth-engine/guides/landsat','https://developers.google.com/earth-engine/datasets/catalog/JRC_GSW1_4_MonthlyHistory']}
METHOD_ID=hashlib.sha256(json.dumps(METHOD,sort_keys=True).encode()).hexdigest()[:16]
POSTER={'eligible_km2':26891,'mean_resistance':.9797,'fraction_ge_095':.9037,'area_lt_090_km2':1508,'pearson_r':.401}

def save(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(obj,allow_nan=False,indent=2),encoding='utf-8');tmp.replace(p)

def mean(a):
    valid=np.isfinite(a);n=valid.sum(axis=0);s=np.where(valid,a,0).sum(axis=0,dtype=np.float64)
    return np.divide(s,n,out=np.full(s.shape,np.nan),where=n>0)

def model(ndvi,nbr,water,years=YEARS,footprint=None):
    a=np.asarray(ndvi,dtype=np.float64);b=np.asarray(nbr,dtype=np.float64);w=np.asarray(water,dtype=np.float64);years=np.asarray(years)
    if a.shape!=b.shape or a.ndim!=3 or w.shape!=a.shape[1:] or len(years)!=len(a) or len(set(years))!=len(years):raise ValueError('Unaligned input or duplicate years')
    if not ((years>=1990)&(years<=2024)).all():raise ValueError('Unexpected year')
    valid=np.isfinite(a)&np.isfinite(b)&(abs(a)<=1)&(abs(b)<=1)
    c=np.where(valid,.6*a+.4*b,np.nan);h=years<=2013;e=years>=2014
    nh=np.isfinite(c[h]).sum(axis=0);ne=np.isfinite(c[e]).sum(axis=0);ref=mean(c[h])
    eligible=np.isfinite(w)&(w>=0)&(w<.9)&(nh>=15)&(ne>=7)&(ref>=.5)
    if footprint is not None:
        if np.shape(footprint)!=w.shape:raise ValueError('Footprint shape mismatch')
        eligible &= np.asarray(footprint,dtype=bool)
    safe=np.where(eligible,ref,np.nan);d=np.minimum(safe,np.maximum(0,safe-c));r=(safe-d)/safe
    rh=mean(r[h]);re=mean(r[e]);delta=re-rh
    if np.any(np.isfinite(r)&((r<0)|(r>1))) or np.any(np.isfinite(d)&((d<0)|(d>safe))):raise ValueError('Bound violation')
    if not np.allclose(r,np.clip(c/safe,0,1),equal_nan=True,atol=1e-12,rtol=0):raise ValueError('Equivalent resistance formula disagrees')
    return dict(C=c,C0=ref,nH=nh,nE=ne,water=w,eligible=eligible,D=d,R=r,RH=rh,RE=re,deltaR=delta)

def tests():
    years=list(range(1990,2025));a=np.full((35,1,8),.8);b=a.copy();w=np.array([[0,0,0,.9,.1,0,0,np.nan]])
    a[24:,:,0]=b[24:,:,0]=.4;a[24:,:,1]=b[24:,:,1]=1;a[24:,:,2]=b[24:,:,2]=-1
    a[:10,:,4]=np.nan;b[24:29,:,5]=np.nan;a[24,:,6]=np.nan
    m=model(a,b,w,years);assert m['eligible'].tolist()==[[True,True,True,False,False,False,True,False]]
    assert np.allclose(m['RE'][0,:3],[.5,1,0]);assert np.isnan(m['R'][24,0,6]);assert m['nE'][0,6]==10
    assert np.isclose(m['D'][24,0,0],.4) and np.isclose(m['D'][24,0,2],.8)
    assert np.allclose(m['deltaR'][0,:3],[-.5,0,-1]);a[:24,:,0]=b[:24,:,0]=.49;assert not model(a,b,w,years)['eligible'][0,0]
    print('CDR numerical self-tests passed: bounds, clipping, missing data, thresholds, equivalent equation.',flush=True)

def tiles():
    return [dict(id=f'r{r:02d}_c{c:02d}',x=X0+c*TILE*30,y=Y1-r*TILE*30,w=min(TILE,W-c*TILE),h=min(TILE,H-r*TILE)) for r in range(math.ceil(H/TILE)) for c in range(math.ceil(W/TILE))]

def pilot_tiles():
    from rasterio.warp import transform
    out=[]
    for name,lon,lat in [('west',-60.775,-2.775),('east',-59.875,-3.075)]:
        x,y=transform('EPSG:4326',CRS,[lon],[lat]);x=X0+round((x[0]-X0)/30)*30-600;y=Y1-round((Y1-y[0])/30)*30+600
        out.append(dict(id=name,x=x,y=y,w=40,h=40))
    return out

def affine(t):return [30,0,t['x'],0,-30,t['y']]

def safe_error(exc):
    # Never log a signed download URL, credential JSON, or raw HTTP headers.
    text=str(exc)
    text=re.sub(r'https?://[^\s<>\"\']+', '[URL redacted]', text)
    text=re.sub(r'(?i)(bearer\s+|(?:token|private_key|authorization|api_key)\s*[:=]\s*)[^\s,;]+', r'\1[redacted]', text)
    if 'PRIVATE KEY' in text or 'private_key' in text.lower():return type(exc).__name__+': [credential details suppressed]'
    return type(exc).__name__+': '+text[:1000]

def read_image(im,bands,t):
    import ee,rasterio
    from rasterio.io import MemoryFile
    stage='requesting pixels'
    try:
        # Use the authenticated API and specify the exact output grid explicitly.
        grid={'dimensions':{'width':int(t['w']),'height':int(t['h'])},
              'affineTransform':{'scaleX':30,'shearX':0,'translateX':float(t['x']),
                                 'shearY':0,'scaleY':-30,'translateY':float(t['y'])},
              'crsCode':CRS}
        payload=ee.data.computePixels({'expression':im.select(bands).unmask(NODATA,False).toFloat(),
                                       'fileFormat':'GEO_TIFF','grid':grid,'bandIds':bands})
        stage='reading GeoTIFF'
        with MemoryFile(payload) as mem,mem.open() as ds:
            stage='validating GeoTIFF grid and bands'
            if ds.crs!=rasterio.crs.CRS.from_string(CRS) or (ds.width,ds.height)!=(t['w'],t['h']) or ds.count!=len(bands) or not np.allclose(tuple(ds.transform)[:6],affine(t),rtol=0,atol=1e-5):
                raise ValueError(f'Expected {CRS}, {t["w"]}x{t["h"]}, {len(bands)} bands, {affine(t)}; received {ds.crs}, {ds.width}x{ds.height}, {ds.count} bands, {tuple(ds.transform)[:6]}')
            if all(ds.descriptions) and list(ds.descriptions)!=bands:raise ValueError(f'Band order mismatch: {ds.descriptions!r} vs {bands!r}')
            a=ds.read(masked=True).astype(np.float64).filled(np.nan)
        a[a==NODATA]=np.nan;return a
    except Exception as exc:
        raise RuntimeError(f'{t["id"]} {stage} ({bands[0]} through {bands[-1]}): {safe_error(exc)}') from None

def download(t):
    import ee
    region=ee.Geometry.Rectangle([t['x'],t['y']-30*t['h'],t['x']+30*t['w'],t['y']],CRS,False)
    def prepare(im,bands,oli):
        qa=im.select('QA_PIXEL');mask=qa.bitwiseAnd(1|2|8|16|32|128|(4 if oli else 0)).eq(0).And(im.select('QA_RADSAT').eq(0))
        sr=im.select(bands,['red','nir','swir']).multiply(.0000275).add(-.2);red,nir,swir=sr.select('red'),sr.select('nir'),sr.select('swir')
        mask=mask.And(sr.gte(0).reduce(ee.Reducer.min())).And(nir.add(red).gt(0)).And(nir.add(swir).gt(0))
        return nir.subtract(red).divide(nir.add(red)).rename('NDVI').addBands(nir.subtract(swir).divide(nir.add(swir)).rename('NBR')).updateMask(mask).toFloat()
    def annual(y):
        col=ee.ImageCollection([ee.Image.constant([0,0]).rename(['NDVI','NBR']).selfMask().toFloat()])
        for mission,(bands,oli) in SENSORS.items():
            raw=ee.ImageCollection(f'LANDSAT/{mission}/C02/T1_L2').filterBounds(region).filterDate(f'{y}-01-01',f'{y+1}-01-01')
            col=col.merge(raw.map(lambda im:prepare(im,bands,oli)))
        return col.median().rename([f'NDVI_{y}',f'NBR_{y}'])
    def chunk(ys):
        names=[f'{b}_{y}' for y in ys for b in ('NDVI','NBR')]
        try:return read_image(ee.Image.cat(*[annual(y) for y in ys]),names,t)
        except RuntimeError as exc:
            print(safe_error(exc),flush=True)
            if len(ys)==1:raise
            mid=len(ys)//2;return np.concatenate([chunk(ys[:mid]),chunk(ys[mid:])])
    parts=[]
    for i in range(0,len(YEARS),2):
        ys=YEARS[i:i+2];parts.append(chunk(ys));print(f'{t["id"]}: indices {ys[0]}–{ys[-1]} downloaded',flush=True)
    a=np.concatenate(parts)
    water=ee.ImageCollection('JRC/GSW1_4/MonthlyHistory').filterDate('1990-01-01','2014-01-01').filterBounds(region)
    def classify(im):
        b=im.select('water');return b.eq(2).rename('wet').addBands(b.eq(1).Or(b.eq(2)).rename('observed')).unmask(0)
    counts=water.map(classify).sum();wet,observed=read_image(counts,['wet','observed'],t)
    freq=np.divide(wet,observed,out=np.full(wet.shape,np.nan),where=observed>0)
    return a[0::2],a[1::2],freq

def raster(path,t,arrays,names):
    import rasterio
    from affine import Affine
    path.parent.mkdir(parents=True,exist_ok=True);a=np.stack(arrays);a=np.where(np.isfinite(a),a,NODATA).astype('float32')
    with rasterio.open(path,'w',driver='GTiff',width=t['w'],height=t['h'],count=len(names),dtype='float32',crs=CRS,transform=Affine(*affine(t)),nodata=NODATA,compress='deflate',predictor=3) as ds:
        ds.write(a);ds.descriptions=tuple(names);ds.update_tags(method_id=METHOD_ID,status=METHOD['status'])

def export_rasters(t,m,ndvi,nbr,base,annual):
    keys=['C0','nH','nE','water','eligible','RH','RE','deltaR'];arrays=[m[k] for k in keys];names=keys.copy()
    if 2024 in YEARS:
        i=YEARS.index(2024);arrays += [m[k][i] for k in ('C','D','R')];names+=['C_2024','D_2024','R_2024']
    raster(base/f'{t["id"]}_summary.tif',t,arrays,names)
    if annual:
        raster(base/f'{t["id"]}_annual.tif',t,[m[k][i] for i in range(len(YEARS)) for k in ('C','D','R')],[f'{k}_{y}' for y in YEARS for k in ('C','D','R')])
        raster(base/f'{t["id"]}_indices.tif',t,[v for i in range(len(YEARS)) for v in (ndvi[i],nbr[i])],[f'{k}_{y}' for y in YEARS for k in ('NDVI','NBR')])

def metrics(m):
    ok=m['eligible'];x=m['C0'][ok];y=m['RE'][ok];n=int(ok.sum());annual={}
    for i,year in enumerate(YEARS):
        q=np.isfinite(m['R'][i]);annual[str(year)]={'count':int(q.sum()),**{f'sum_{k}':float(m[k][i][q].sum()) for k in ('R','D','C')}}
    return dict(pixels=int(ok.size),eligible_pixels=n,sum_R=float(y.sum()),ge095=int((y>=.95).sum()),lt090=int((y<.9).sum()),sum_C0=float(x.sum()),sum_C0_sq=float((x*x).sum()),sum_RE_sq=float((y*y).sum()),sum_C0_RE=float((x*y).sum()),annual=annual)

def combine(rows):
    s={k:sum(r[k] for r in rows) for k in ['pixels','eligible_pixels','sum_R','ge095','lt090','sum_C0','sum_C0_sq','sum_RE_sq','sum_C0_RE']};n=s['eligible_pixels'];dx=n*s['sum_C0_sq']-s['sum_C0']**2;dy=n*s['sum_RE_sq']-s['sum_R']**2;annual=[]
    for y in YEARS:
        a=[r['annual'][str(y)] for r in rows];count=sum(v['count'] for v in a);annual.append({'year':y,'valid_eligible_pixels':count,**{f'mean_{k}':sum(v[f'sum_{k}'] for v in a)/count if count else None for k in ('R','D','C')}})
    return dict(processed_pixels=s['pixels'],eligible_pixels=n,eligible_km2=n*.0009,mean_resistance=s['sum_R']/n if n else None,fraction_ge_095=s['ge095']/n if n else None,area_lt_090_km2=s['lt090']*.0009,pearson_r_all_eligible=max(-1,min(1,(n*s['sum_C0_RE']-s['sum_C0']*s['sum_R'])/math.sqrt(dx*dy))) if n>1 and dx>0 and dy>0 else None,annual=annual)

def feature(t,row):
    from rasterio.warp import transform
    x,y=t['x'],t['y'];xx=x+30*t['w'];yy=y-30*t['h'];lon,lat=transform(CRS,'EPSG:4326',[x,xx,xx,x,x],[y,y,yy,yy,y]);n=row['eligible_pixels']
    return {'type':'Feature','geometry':{'type':'Polygon','coordinates':[list(map(list,zip(lon,lat)))]},'properties':{'tile_id':t['id'],'eligible_pixels':n,'mean_resistance':row['sum_R']/n if n else None,'eligible_fraction':n/row['pixels']}}

def publish(mode,plan,done):
    base=ROOT/mode;summary=combine([v['metrics'] for v in done.values()]);summary.update(mode=mode,complete=len(done)==len(plan),tiles_done=len(done),tiles_total=len(plan),method_id=METHOD_ID,method=METHOD,poster_reported_results=POSTER,comparison_status='Not comparable as replication: unknown original inputs and footprint.',area_note='Projected grid area: 900 m² per pixel; not geodesic. Partial tiles are not a regional estimate.',correlation_note='All eligible pixels, not poster sample of 100,000.')
    save(base/'summary.json',summary);save(base/'tiles.geojson',{'type':'FeatureCollection','features':[feature(v['tile'],v['metrics']) for v in done.values()]})
    fields=['year','valid_eligible_pixels','mean_R','mean_D','mean_C']
    with (base/'annual.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(summary['annual'])
    from openpyxl import Workbook
    wb=Workbook();ws=wb.active;ws.title='Annual eligible observations';ws.append(fields)
    for r in summary['annual']:ws.append([r[k] for k in fields])
    ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions;meta=wb.create_sheet('Metadata')
    for k,v in summary.items():
        if k!='annual':meta.append([k,json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v])
    wb.save(base/'annual.xlsx');print(f'{mode}: {len(done)}/{len(plan)} tiles; eligible pixels {summary["eligible_pixels"]}; mean R {summary["mean_resistance"]}',flush=True)

def run(mode,max_tiles):
    import ee
    from google.oauth2 import service_account
    try:
        info=json.loads(os.environ['GEE_CREDENTIALS']);creds=service_account.Credentials.from_service_account_info(info,scopes=['https://www.googleapis.com/auth/earthengine','https://www.googleapis.com/auth/cloud-platform']);ee.Initialize(creds,project=info['project_id'])
    except Exception:raise SystemExit('Earth Engine initialization failed; check secret and permissions') from None
    native_only=mode=='landscape-native'
    if native_only:mode='region'
    plan=pilot_tiles() if mode=='pilot' else tiles();base=ROOT/mode;checkpoint=base/'checkpoint.json'
    if mode=='region':
        p=ROOT/'pilot'/'summary.json'
        if not p.exists():raise SystemExit('Complete pilot first')
        pilot=json.loads(p.read_text())
        if not pilot['complete'] or not pilot['eligible_pixels'] or pilot['method_id']!=METHOD_ID:raise SystemExit('Complete eligible pilot with matching method first')
    state=json.loads(checkpoint.read_text()) if checkpoint.exists() else {'method_id':METHOD_ID,'tiles':{}}
    if state['method_id']!=METHOD_ID:raise ValueError('Method changed; use new archive rather than mixing results')
    done=state['tiles']
    if native_only:
        cdr_landscape.backfill_native(METHOD_ID,done,YEARS,read_image,max_tiles)
        cdr_landscape.publish_native(METHOD_ID,plan,done)
        return
    pending=[t for t in plan if t['id'] not in done];processed=0
    # Backfill sensitivity for previously finished tiles without altering their original metrics.
    backfill=[t for t in plan if t['id'] in done and done[t['id']].get('sensitivity',{}).get('version')!=sensitivity.VERSION]
    reference_backfill=[t for t in plan if t['id'] in done and (done[t['id']].get('reference_study',{}).get('version')!=reference_study.VERSION or (mode=='region' and not done[t['id']].get('reference_study',{}).get('raster_digest'))) and t not in backfill]
    # Interleave new reconstruction tiles with backfill so the regional archive keeps growing.
    landscape_backfill=[t for t in plan if mode=='region' and t['id'] in done and t not in backfill and t not in reference_backfill and not cdr_landscape.completed(t,METHOD_ID)]
    old=backfill+reference_backfill+landscape_backfill
    pending=[t for i in range(max(len(old),len(pending))) for t in ((old[i:i+1])+(pending[i:i+1]))]
    if pending:
        probe=dict(pending[0],w=2,h=2)
        try:
            a=read_image(ee.Image.constant(1).rename('probe'),['probe'],probe)
            if a.shape!=(1,2,2) or not np.all(a==1):raise ValueError('Constant pixel probe returned unexpected values')
            print('Authenticated pixel transfer and 30 m grid probe passed',flush=True)
        except Exception as exc:
            raise SystemExit('Pixel transfer probe failed: '+safe_error(exc)) from None
    for t in pending[:max_tiles]:
        try:
            ndvi,nbr,water=download(t);m=model(ndvi,nbr,water);row=metrics(m)
            sens=sensitivity.evaluate(ndvi,nbr,water,YEARS,m)
            refs=reference_study.evaluate(m,YEARS)
            if t['id'] in done:
                old=done[t['id']]['metrics']
                if old['eligible_pixels']!=row['eligible_pixels'] or not math.isclose(old['sum_R'],row['sum_R'],rel_tol=1e-8,abs_tol=1e-7):
                    raise ValueError('Previously archived tile differs from newly retrieved baseline; investigate source drift before sensitivity backfill')
                if mode=='region': refs.update(reference_rasters.archive_historical(t,m,YEARS,refs,METHOD_ID))
                done[t['id']]['sensitivity']=sens
                done[t['id']]['reference_study']=refs
            else:
                if mode=='region': refs.update(reference_rasters.archive_historical(t,m,YEARS,refs,METHOD_ID))
                export_rasters(t,m,ndvi,nbr,base/'rasters' if mode=='pilot' else Path('cdr-run-rasters'),annual=mode=='pilot')
                done[t['id']]={'tile':t,'metrics':row,'sensitivity':sens,'reference_study':refs}
            save(checkpoint,state);processed+=1
            if mode=='region':
                try:
                    cdr_landscape.process(t,m,YEARS,read_image,METHOD_ID)
                except Exception as exc:
                    print('Landscape extension pending:',safe_error(exc),flush=True)
            print(f'{t["id"]} completed: {row["eligible_pixels"]} eligible pixels',flush=True)
        except Exception as exc:
            print(f'{t["id"]}: failed: {safe_error(exc)}',flush=True)
            if not processed:raise SystemExit('No new tile completed; no failed tile marked complete') from None
            break
    publish(mode,plan,done)
    sensitivity.publish(base,mode,plan,done,METHOD_ID)
    reference_study.publish(base,plan,done,METHOD_ID)
    if mode=='region':
        cdr_landscape.backfill_native(METHOD_ID,done,YEARS,read_image,2)
        cdr_landscape.publish(METHOD_ID,plan,done)
        cdr_landscape.publish_native(METHOD_ID,plan,done)
    if mode=='pilot' and len(done)==len(plan) and not any(v['metrics']['eligible_pixels'] for v in done.values()):raise SystemExit('No eligible pilot pixels; inspect coverage before scaling up')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--mode',choices=['pilot','region','landscape-native','self-test'],default='pilot');p.add_argument('--max-tiles',type=int,default=2);args=p.parse_args();tests();sensitivity.tests(model,YEARS);reference_study.tests(model,YEARS);cdr_landscape.tests()
    if args.mode!='self-test':
        if not 1<=args.max_tiles<=4:raise SystemExit('max-tiles must be 1–4')
        run(args.mode,args.max_tiles)
