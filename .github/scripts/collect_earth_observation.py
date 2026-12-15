"""Independent Earth observation archives: quality screened MODIS and Sentinel-1.
Cell summaries, not CDR inputs. No credentials or native imagery published.
"""
import argparse,csv,json,math,os,sys
from datetime import datetime,timezone,timedelta
from pathlib import Path
from openpyxl import Workbook

PRODUCTS={
 'lai':dict(dataset='MODIS/061/MCD15A3H',label='MODIS LAI and FPAR',source_resolution_m=500,metrics=['lai','fpar'],units=['m²/m²','fraction'],ranges=[[0,10],[0,1]],cadence='4-day composite',method='Paired LAI/FPAR, raw 0–100, scales 0.1/0.01; MODLAND good, detector good, cloud clear, main algorithm (including saturation); land only, no snow, cirrus, internal cloud or shadow. Native product projection; valid fraction relative to whole cell.'),
 'gpp':dict(dataset='MODIS/061/MOD17A2H',label='MODIS GPP',source_resolution_m=500,metrics=['gpp'],units=['kg C/m²/composite'],ranges=[[0,.3]],cadence='8-day cumulative composite (shorter at year end)',method='Gpp raw 0–3000 scaled by 0.0001; Psn_QC MODLAND good, detector good, clear cloud state, confidence 0–1. Non-gap-filled product. Means are per valid pixel, not area-integrated carbon uptake. Native product projection; valid fraction relative to whole cell.'),
 'radar':dict(dataset='COPERNICUS/S1_GRD',label='Sentinel-1 radar',source_resolution_m=10,analysis_sample_m=100,metrics=['vv','vh','vv_minus_vh','angle'],units=['dB','dB','dB','degrees'],ranges=[[-60,10],[-60,10],[-70,70],[30,45]],cadence='individual scene',method='IW, 10 m, dual VV/VH, separate scenes with platform, pass and relative orbit retained. Paired finite range and incidence angle 30–45° mask. Nearest-neighbor samples on fixed EPSG:32620 100 m grid; arithmetic mean in dB (not linear-power mean). Scene footprint coverage relative to whole cell. No radiometric terrain flattening, forest or inundation classification.')
}
ROOT=Path('data/earth_observation')
SCHEMA='earth-observation-v1'
def save(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(obj,allow_nan=False,separators=(',',':')),encoding='utf-8');t.replace(p)
def valid_number(v):return isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v)
def validate(features,grid,p):
    rows=sorted([f['properties'] for f in features],key=lambda a:a['cell_index'])
    if [x['cell_index'] for x in rows]!=list(range(80)):raise ValueError('Incomplete cell grid')
    out=[]
    for row,cell in zip(rows,grid):
        if row['site_id']!=cell['properties']['site_id']:raise ValueError('Site mismatch')
        q=row.get('coverage');v=[row.get(k) for k in p['metrics']]
        if not valid_number(q) or not 0<=q<=1.000001:raise ValueError('Invalid coverage')
        for x,(lo,hi) in zip(v,p['ranges']):
            if x is not None and (not valid_number(x) or not lo-1e-6<=x<=hi+1e-6):raise ValueError('Invalid physical value')
        if (q==0 and any(x is not None for x in v)) or (q>0 and any(x is None for x in v)):raise ValueError('Inconsistent paired mask')
        out.append([None if x is None else round(x,7) for x in v]+[round(min(q,1),9)])
    return out
def choose(catalog,done,limit):
    missing=[r for r in catalog if r['id'] not in done]
    # First discover latest unarchived acquisition, then backfill newest missing.
    return sorted(missing,key=lambda r:(r['time'],r['id']),reverse=True)[:limit]
def get_catalog(ee,collection,radar):
    keys=['system:index','system:time_start']+(['orbitProperties_pass','relativeOrbitNumber_start','platform_number'] if radar else [])
    # Aggregate one tuple per image to preserve alignment across metadata fields.
    # Catalog is lightweight metadata; no pixel request.
    def add(im):return im.set('dc_catalog',ee.List([im.get(k) for k in keys]))
    arr=collection.map(add).aggregate_array('dc_catalog').getInfo()
    result=[]
    for row in arr:
        if len(row)!=len(keys) or not isinstance(row[0],str) or not valid_number(row[1]):raise ValueError('Invalid source catalogue')
        date=datetime.fromtimestamp(row[1]/1000,timezone.utc)
        r=dict(id=row[0],time=date.isoformat(),date=date.date().isoformat())
        if radar:
            if row[2] not in ('ASCENDING','DESCENDING') or not valid_number(row[3]) or row[4] is None:raise ValueError('Missing radar orbit metadata')
            r.update(pass_direction=row[2],relative_orbit=int(row[3]),platform=str(row[4]),series=f'{row[2]}-{int(row[3])}-{row[4]}')
        else:r['series']='composite'
        result.append(r)
    if len({r['id'] for r in result})!=len(result):raise ValueError('Duplicate source IDs')
    return sorted(result,key=lambda r:(r['time'],r['id']))
def bands(ee,img,key):
    if key=='lai':
        raw=img.select(['Lai','Fpar'])
        qc=img.select('FparLai_QC');extra=img.select('FparExtra_QC')
        good=qc.bitwiseAnd(1|4|24).eq(0).And(qc.rightShift(5).bitwiseAnd(7).lte(1)).And(extra.bitwiseAnd(3|4|16|32|64).eq(0))
        good=good.And(raw.gte(0).And(raw.lte(100)).reduce(ee.Reducer.min())).And(raw.mask().reduce(ee.Reducer.min()))
        out=raw.multiply(ee.Image.constant([.1,.01])).rename(['lai','fpar'])
        projection=raw.select('Lai').projection()
    elif key=='gpp':
        raw=img.select('Gpp');qc=img.select('Psn_QC')
        good=qc.bitwiseAnd(1|4|24).eq(0).And(qc.rightShift(5).bitwiseAnd(7).lte(1)).And(raw.gte(0)).And(raw.lte(3000)).And(raw.mask())
        out=raw.multiply(.0001).rename('gpp');projection=raw.projection()
    else:
        raw=img.select(['VV','VH','angle']);vv=raw.select('VV');vh=raw.select('VH');angle=raw.select('angle')
        good=vv.gte(-60).And(vv.lte(10)).And(vh.gte(-60)).And(vh.lte(10)).And(angle.gte(30)).And(angle.lte(45)).And(raw.mask().reduce(ee.Reducer.min()))
        out=vv.rename('vv').addBands(vh.rename('vh')).addBands(vv.subtract(vh).rename('vv_minus_vh')).addBands(angle.rename('angle'))
        projection=ee.Projection('EPSG:32620').atScale(100)
    return out.updateMask(good).addBands(good.unmask(0,False).rename('coverage').toFloat()),projection
def export(root,year,records,grid,p):
    records=sorted(records.values(),key=lambda r:(r['time'],r['id']))
    save(root/f'observations_{year}.json',dict(schema=SCHEMA,product=p['dataset'],year=year,records=records))
    headers=['source_id','time_utc','series','cell_index','site_id','latitude','longitude',*p['metrics'],'coverage']
    wb=Workbook(write_only=True);ws=wb.create_sheet('Observations');ws.append(headers)
    with (root/f'observations_{year}.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(headers)
        for r in records:
            for i,vals in enumerate(r['values']):
                g=grid[i]['properties'];line=[r['id'],r['time'],r['series'],i,g['site_id'],g['latitude'],g['longitude'],*vals];w.writerow(line);ws.append(line)
    m=wb.create_sheet('Metadata')
    for k,v in p.items():m.append([k,json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v])
    wb.save(root/f'observations_{year}.xlsx')
def collect(ee,cells,grid,key,limit):
    p=PRODUCTS[key];root=ROOT/key;root.mkdir(parents=True,exist_ok=True)
    area=ee.Geometry.Rectangle([-61.875,-3.875,-59.375,-1.875],geodesic=False)
    col=ee.ImageCollection(p['dataset']).filterBounds(area)
    if key=='radar':
        col=col.filter(ee.Filter.eq('instrumentMode','IW')).filter(ee.Filter.eq('resolution_meters',10)).filter(ee.Filter.listContains('transmitterReceiverPolarisation','VV')).filter(ee.Filter.listContains('transmitterReceiverPolarisation','VH'))
    # Avoid attempting a MODIS composite that has not yet closed.
    if key!='radar':col=col.filterDate('2000-01-01',(datetime.now(timezone.utc)-timedelta(days=8 if key=='gpp' else 4)).date().isoformat())
    catalog=get_catalog(ee,col,key=='radar')
    if not catalog:raise ValueError('Empty source catalogue')
    archive={}
    for path in sorted(root.glob('observations_????.json')):
        d=json.loads(path.read_text())
        if d['schema']!=SCHEMA or d['product']!=p['dataset']:raise ValueError('Archive method mismatch')
        archive[d['year']]={r['id']:r for r in d['records']}
    done={r for a in archive.values() for r in a};errors=0
    for r in choose(catalog,done,limit):
        try:
            img=ee.Image(col.filter(ee.Filter.eq('system:index',r['id'])).first())
            a,projection=bands(ee,img,key)
            kwargs=dict(collection=cells,reducer=ee.Reducer.mean(),crs=projection,tileScale=4)
            # Explicit 100 m fixed projected sampling rather than imply native 10 m resolution.
            if key=='radar':kwargs['scale']=100
            features=a.reduceRegions(**kwargs).getInfo()['features']
            v=validate(features,grid,p)
            y=int(r['date'][:4]);record={**r,'values':v};archive.setdefault(y,{})[r['id']]=record
            export(root,y,archive[y],grid,p)
            print(key,r['id'],'archived;',sum(x[-1]>0 for x in v),'cells with observations',flush=True)
        except Exception as exc:
            errors+=1
            print(key,r['id'],'collection failed:',type(exc).__name__,flush=True)
    # Keep only actual archived records in observation index; record catalogue coverage separately.
    all_rows=sorted([r for a in archive.values() for r in a.values()],key=lambda r:(r['time'],r['id']))
    save(root/'index.json',dict(schema=SCHEMA,product=p,cell_count=80,catalog_count=len(catalog),archived_count=len(all_rows),catalog_first=catalog[0]['date'],catalog_latest=catalog[-1]['date'],latest_date=all_rows[-1]['date'] if all_rows else None,last_run_errors=errors,years=[dict(year=y,file=f'observations_{y}.json',records=len(a)) for y,a in sorted(archive.items())],series=sorted({r['series'] for r in all_rows})))
    return errors
def tests():
    grid=[{'properties':{'site_id':str(i)}} for i in range(80)]
    rows=[{'properties':{'cell_index':i,'site_id':str(i),'coverage':1,'gpp':.12}} for i in range(80)]
    assert len(validate(rows,grid,PRODUCTS['gpp']))==80
    rows[0]['properties']['coverage']=0
    try:validate(rows,grid,PRODUCTS['gpp']);raise AssertionError('Mask test failed')
    except ValueError:pass
    a=[{'id':'a','time':'2024'},{'id':'b','time':'2025'},{'id':'c','time':'2026'}]
    assert [v['id'] for v in choose(a,{'c'},2)]==['b','a']
    print('Earth observation validation and bounded backfill tests passed.')
def main():
    p=argparse.ArgumentParser();p.add_argument('--product',choices=['lai','gpp','radar']);p.add_argument('--limit',type=int,default=4);p.add_argument('--self-test',action='store_true');args=p.parse_args();tests()
    if args.self_test:return
    if args.product is None or not 1<=args.limit<=12:raise SystemExit('Select product and limit 1–12')
    import ee
    from google.oauth2 import service_account
    try:
        info=json.loads(os.environ['GEE_CREDENTIALS']);creds=service_account.Credentials.from_service_account_info(info,scopes=['https://www.googleapis.com/auth/earthengine','https://www.googleapis.com/auth/cloud-platform']);ee.Initialize(creds,project=info['project_id'])
    except Exception:raise SystemExit('Earth Engine initialization failed') from None
    grid=sorted(json.loads(Path('data/regional/maps/grid.geojson').read_text())['features'],key=lambda f:f['properties']['cell_index'])
    if [g['properties']['cell_index'] for g in grid]!=list(range(80)):raise ValueError('Unexpected grid')
    cells=ee.FeatureCollection([ee.Feature(ee.Geometry(g['geometry'],geodesic=False),{k:g['properties'][k] for k in ('cell_index','site_id')}) for g in grid])
    collect(ee,cells,grid,args.product,args.limit)
if __name__=='__main__':main()
