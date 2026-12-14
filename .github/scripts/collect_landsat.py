"""Exploratory annual Landsat spectral means; not the validated CDR model."""
import csv, json, math, os, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from openpyxl import Workbook

ROOT=Path('data/landsat')
METHOD=('Landsat Collection 2 Tier 1 Level 2; scaled surface reflectance; QA_PIXEL fill, dilated cloud, cloud, shadow, snow, water and OLI cirrus excluded; QA_RADSAT=0; nonnegative inputs and positive denominators; per-scene paired NDVI/NBR, annual pixel medians then cell means at 30 m in EPSG:32620. No cross-sensor harmonization or forest eligibility mask. Valid fraction includes all cell area; not CDR.')
SENSORS={'LT05':(['SR_B3','SR_B4','SR_B7'],False),'LE07':(['SR_B3','SR_B4','SR_B7'],False),'LC08':(['SR_B4','SR_B5','SR_B7'],True),'LC09':(['SR_B4','SR_B5','SR_B7'],True)}

def save(p,obj):
    s=json.dumps(obj,separators=(',',':'),allow_nan=False)
    if p.exists() and p.read_text()==s:return
    t=p.with_suffix(p.suffix+'.tmp');t.write_text(s);t.replace(p)

def validate(row):
    vals=[row.get('NDVI'),row.get('NBR'),row.get('valid_fraction'),row.get('mean_valid_observations')]
    a,b,q,n=vals
    if q is None or not math.isfinite(q) or not 0<=q<=1.000001:raise ValueError('Invalid coverage')
    if n is None or not math.isfinite(n) or n<0:raise ValueError('Invalid observation count')
    if any(v is not None and (not math.isfinite(v) or not -1.000001<=v<=1.000001) for v in (a,b)):raise ValueError('Invalid spectral index')
    if (a is None)!=(b is None) or (q==0)!=(a is None):raise ValueError('Inconsistent mask')
    return [None if a is None else round(a,7),None if b is None else round(b,7),round(min(q,1),9),round(n,6)]

def export(year, rows, grid):
    date=f'{year}-01-01'; vals=[rows[str(i)] for i in range(80)]
    fields=['year','cell_index','site_id','latitude','longitude','ndvi','nbr','valid_fraction','mean_valid_observations','source']
    wb=Workbook();ws=wb.active;ws.title='Landsat';ws.append(fields)
    with (ROOT/f'landsat_{year}.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(fields)
        for i,v in enumerate(vals):
            p=grid[i]['properties'];r=[year,i,p['site_id'],p['latitude'],p['longitude'],*v,'USGS Landsat C2 T1 L2'];w.writerow(r);ws.append(r)
    ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
    for c in ws.columns:ws.column_dimensions[c[0].column_letter].width=25
    m=wb.create_sheet('Metadata')
    for r in [('Method',METHOD),('Source','https://www.usgs.gov/landsat-missions/landsat-collection-2-level-2-science-products'),('Time','Full calendar year; date label is January 1'),('Grid','0.25 degree monitoring cells, not forest mask or exact raster extent'),('Missing','Blank index means no usable paired observations, never zero-filled'),('Units','Indices and coverage dimensionless; valid observation count is mean per pixel including unobserved pixels')]:m.append(r)
    m.column_dimensions['A'].width=24;m.column_dimensions['B'].width=115
    wb.save(ROOT/f'landsat_{year}.xlsx')
    save(ROOT/f'annual_{year}.json',{'year':year,'dates':[date],'values':[vals]})

def publish_index(grid,target):
    years=[];series={'dates':[],'values':[]}
    for p in sorted(ROOT.glob('annual_????.json')):
        a=json.loads(p.read_text());years.append({'year':a['year'],'file':p.name,'dates':a['dates']});series['dates']+=a['dates'];series['values']+=a['values']
    if years:
        vals=series['values'][-1];latest=series['dates'][-1]
        save(ROOT/'landsat_latest.geojson',{'type':'FeatureCollection','features':[{**f,'properties':{**f['properties'],'year':int(latest[:4]),'ndvi':v[0],'nbr':v[1],'valid_fraction':v[2],'mean_valid_observations':v[3]}} for f,v in zip(grid,vals)]})
        save(ROOT/'series.json',series)
    else:latest=None
    pending=[]
    for p in sorted((ROOT/'work').glob('*.json')):
        obj=json.loads(p.read_text());pending.append({'year':obj['year'],'completed_cells':len(obj['rows'])})
    save(ROOT/'index.json',{'dataset':'USGS Landsat Collection 2 Tier 1 Level 2','method':METHOD,'cell_count':80,'latest_date':latest,'archived_count':len(years),'catalog_count':target-1990+1,'catalog_first':'1990-01-01','target_last_year':target,'years':years,'pending':pending})

def main():
    import ee
    from google.oauth2 import service_account
    try:
        info=json.loads(os.environ['GEE_CREDENTIALS']); creds=service_account.Credentials.from_service_account_info(info,scopes=['https://www.googleapis.com/auth/earthengine','https://www.googleapis.com/auth/cloud-platform']);project=info['project_id']
    except Exception:raise SystemExit('Invalid or missing GEE_CREDENTIALS') from None
    ee.Initialize(creds,project=project)
    ROOT.mkdir(parents=True,exist_ok=True); (ROOT/'work').mkdir(exist_ok=True)
    grid=sorted(json.loads(Path('data/regional/maps/grid.geojson').read_text())['features'],key=lambda f:f['properties']['cell_index'])
    if [f['properties']['cell_index'] for f in grid]!=list(range(80)):raise ValueError('Unexpected grid')
    # A 30-day publication buffer before calling a calendar year complete.
    target=(datetime.now(timezone.utc).date()-timedelta(days=30)).year-1
    mode=os.getenv('MODE','current')
    if mode not in ('current','history'):raise ValueError('Invalid mode')
    wanted=[target] if mode=='current' else list(range(target,1989,-1))
    year=next((y for y in wanted if not (ROOT/f'annual_{y}.json').exists()),None)
    if year is None:publish_index(grid,target);print('Requested archive is complete');return
    checkpoint=ROOT/'work'/f'{year}.json'
    state=json.loads(checkpoint.read_text()) if checkpoint.exists() else {'year':year,'rows':{},'method':METHOD}
    if state['method']!=METHOD:raise ValueError('Checkpoint method differs')
    rows=state['rows'];start,end=f'{year}-01-01',f'{year+1}-01-01'
    def prepare(image,bands,oli):
        qa=image.select('QA_PIXEL');bits=1|2|8|16|32|128|(4 if oli else 0)
        mask=qa.bitwiseAnd(bits).eq(0).And(image.select('QA_RADSAT').eq(0))
        sr=image.select(bands,['red','nir','swir2']).multiply(.0000275).add(-.2)
        red,nir,swir=sr.select('red'),sr.select('nir'),sr.select('swir2')
        mask=mask.And(sr.gte(0).reduce(ee.Reducer.min())).And(nir.add(red).gt(0)).And(nir.add(swir).gt(0))
        return nir.subtract(red).divide(nir.add(red)).rename('NDVI').addBands(nir.subtract(swir).divide(nir.add(swir)).rename('NBR')).updateMask(mask).toFloat().copyProperties(image,['system:time_start'])
    def calculate(ids):
        cells=ee.FeatureCollection([ee.Feature(ee.Geometry(grid[i]['geometry'],geodesic=False),{'cell_index':i,'site_id':grid[i]['properties']['site_id']}) for i in ids])
        merged=None
        for mission,(bands,oli) in SENSORS.items():
            raw=ee.ImageCollection(f'LANDSAT/{mission}/C02/T1_L2').filterBounds(cells.geometry()).filterDate(start,end)
            processed=raw.map(lambda im:prepare(im,bands,oli))
            merged=processed if merged is None else merged.merge(processed)
        # Add a fully masked two-band placeholder to handle regions with no scenes.
        placeholder=ee.Image.constant([0,0]).rename(['NDVI','NBR']).selfMask().toFloat()
        merged=merged.merge(ee.ImageCollection([placeholder]))
        composite=merged.median();obs=merged.select('NDVI').count().unmask(0,False).rename('mean_valid_observations')
        result=composite.addBands(obs).addBands(obs.gt(0).rename('valid_fraction')).reduceRegions(collection=cells,reducer=ee.Reducer.mean(),scale=30,crs='EPSG:32620',tileScale=4).getInfo()['features']
        out={}
        for f in result:
            p=f['properties'];i=p['cell_index']
            if i not in ids or str(i) in out or p['site_id']!=grid[i]['properties']['site_id']:raise ValueError('Grid mismatch')
            out[str(i)]=validate(p)
        if set(out)!=set(map(str,ids)):raise ValueError('Incomplete batch')
        return out
    began=time.monotonic();initial=len(rows)
    pending=[i for i in range(80) if str(i) not in rows]
    batch_size=max(1,min(4,int(os.getenv('BATCH_SIZE','2'))))
    for off in range(0,len(pending),batch_size):
        if time.monotonic()-began>20*60:break
        ids=pending[off:off+batch_size]
        try:result=calculate(ids)
        except Exception as exc:
            # Never mark an unsuccessful cell as missing data. Avoid logging credentials.
            print(f'Batch {ids} failed ({type(exc).__name__}); will retry on next run.',flush=True)
            if len(rows)==initial:raise RuntimeError('No batch progress; inspect Earth Engine limits or reduce batch size') from None
            break
        rows.update(result);save(checkpoint,state);print(f'{year}: {len(rows)}/80 cells saved',flush=True)
    if len(rows)==80:
        export(year,rows,grid);checkpoint.unlink();print(f'{year} complete')
    publish_index(grid,target)
if __name__=='__main__':main()
