"""Quality-screened MOD13Q1 cell means; no credentials or imagery in output."""
import csv, json, math, os, time
from datetime import datetime, timezone
from pathlib import Path
from openpyxl import Workbook
ROOT=Path('data/vegetation')
DATASET='MODIS/061/MOD13Q1'
METHOD='SummaryQA=0; DetailedQA land=1, adjacent/mixed cloud and shadow bits clear; both indices within product range. Valid fraction relative to full cell footprint, including water. No forest-only mask.'

def write(path, obj):
    s=json.dumps(obj,separators=(',',':'),allow_nan=False)
    if not path.exists() or path.read_text()!=s:
        tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(s);tmp.replace(path)

def validate(rows, grid):
    rows=sorted(rows,key=lambda p:p['cell_index'])
    if [p['cell_index'] for p in rows]!=list(range(80)): raise ValueError('Incomplete grid')
    out=[]
    for p,f in zip(rows,grid):
        if p['site_id']!=f['properties']['site_id']: raise ValueError('Site mismatch')
        q=p.get('valid_fraction')
        if q is None or not math.isfinite(q) or not 0<=q<=1.000001: raise ValueError('Invalid coverage')
        v=[p.get(k) for k in ['NDVI','EVI']]
        if any(x is not None and (not math.isfinite(x) or not -0.200001<=x<=1.000001) for x in v): raise ValueError('Invalid index')
        if (v[0] is None)!=(v[1] is None) or (q==0 and any(x is not None for x in v)) or (q>0 and any(x is None for x in v)): raise ValueError('Inconsistent mask')
        out.append([None if x is None else round(x,7) for x in v]+[round(min(q,1),9)])
    return out

def export(year, records, grid):
    dates=sorted(records); fields=['composite_start','cell_index','site_id','latitude','longitude','ndvi','evi','valid_fraction','source']
    payload={'year':year,'dates':dates,'values':[records[d] for d in dates]}
    dest=ROOT/f'composites_{year}.json'; old=dest.read_text() if dest.exists() else None
    write(dest,payload)
    if old==dest.read_text() and (ROOT/f'vegetation_{year}.csv').exists() and (ROOT/f'vegetation_{year}.xlsx').exists():return
    wb=Workbook(); ws=wb.active;ws.title='Vegetation';ws.append(fields)
    with (ROOT/f'vegetation_{year}.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow(fields)
        for d in dates:
            for i,vals in enumerate(records[d]):
                p=grid[i]['properties'];r=[d,i,p['site_id'],p['latitude'],p['longitude'],*vals,DATASET];w.writerow(r);ws.append(r)
    ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
    for c in ws.columns:ws.column_dimensions[c[0].column_letter].width=24
    m=wb.create_sheet('Metadata')
    for r in [('Dataset',DATASET),('DOI','https://doi.org/10.5067/MODIS/MOD13Q1.061'),('Method',METHOD),('Native resolution','250 m nominal; means aggregated to 0.25 degree cells'),('Dates','Composite start, not individual acquisition date'),('Missing','Blank index means no valid pixels; never zero-filled')]:m.append(r)
    m.column_dimensions['A'].width=24;m.column_dimensions['B'].width=110
    wb.save(ROOT/f'vegetation_{year}.xlsx')

def main():
    import ee
    from google.oauth2 import service_account
    try:
        info=json.loads(os.environ['GEE_CREDENTIALS']); creds=service_account.Credentials.from_service_account_info(info,scopes=['https://www.googleapis.com/auth/earthengine','https://www.googleapis.com/auth/cloud-platform']); project=info['project_id']
    except Exception:raise SystemExit('Invalid or missing GEE_CREDENTIALS') from None
    ee.Initialize(creds,project=project)
    ROOT.mkdir(parents=True,exist_ok=True)
    grid=sorted(json.loads(Path('data/regional/maps/grid.geojson').read_text())['features'],key=lambda f:f['properties']['cell_index'])
    assert [f['properties']['cell_index'] for f in grid]==list(range(80))
    cells=ee.FeatureCollection([ee.Feature(ee.Geometry(f['geometry'],geodesic=False),{k:f['properties'][k] for k in ('cell_index','site_id')}) for f in grid])
    collection=ee.ImageCollection(DATASET).filterBounds(ee.Geometry.Rectangle([-61.875,-3.875,-59.375,-1.875],geodesic=False)).sort('system:time_start')
    ids=collection.aggregate_array('system:index').getInfo(); times=collection.aggregate_array('system:time_start').getInfo()
    available={datetime.fromtimestamp(t/1000,timezone.utc).date().isoformat():i for i,t in zip(ids,times)}
    if not available or len(ids)!=len(times) or len(available)!=len(ids):raise ValueError('Invalid collection catalog')
    archive={}
    for p in sorted(ROOT.glob('composites_????.json')):
        obj=json.loads(p.read_text());archive[int(obj['year'])]=dict(zip(obj['dates'],obj['values']))
    existing={d for r in archive.values() for d in r}
    mode=os.getenv('MODE','current'); dates=sorted(available)
    if mode=='current':todo=dates[-2:]
    elif mode=='history':
        missing=[d for d in dates if d not in existing]; todo=[d for d in missing if d[:4]==missing[-1][:4]][-24:] if missing else []
    else:raise ValueError('Unknown collection mode')
    touched=set()
    for d in todo:
        img=ee.Image(collection.filter(ee.Filter.eq('system:index',available[d])).first());qa=img.select('DetailedQA');raw=img.select(['NDVI','EVI'])
        valid=(img.select('SummaryQA').eq(0).And(qa.rightShift(11).bitwiseAnd(7).eq(1)).And(qa.bitwiseAnd(1<<8).eq(0)).And(qa.bitwiseAnd(1<<10).eq(0)).And(qa.bitwiseAnd(1<<15).eq(0)).And(raw.gte(-2000).And(raw.lte(10000)).reduce(ee.Reducer.min())))
        bands=raw.multiply(.0001).updateMask(valid).addBands(valid.unmask(0).rename('valid_fraction'))
        result=bands.reduceRegions(collection=cells,reducer=ee.Reducer.mean(),crs=raw.select('NDVI').projection(),tileScale=4).getInfo()['features']
        vals=validate([f['properties'] for f in result],grid);year=int(d[:4]);archive.setdefault(year,{})[d]=vals;touched.add(year)
        print(f'{d}: {sum(v[0] is not None for v in vals)}/80 valid cells; coverage {sum(v[2] for v in vals)/80:.3f}',flush=True)
        time.sleep(1)
    for year in sorted(touched):export(year,archive[year],grid)
    if not archive:raise ValueError('No archive')
    all_dates=sorted(d for a in archive.values() for d in a);latest=all_dates[-1];vals=archive[int(latest[:4])][latest]
    features=[{**f,'properties':{**f['properties'],'composite_start':latest,'ndvi':vals[i][0],'evi':vals[i][1],'valid_fraction':vals[i][2]}} for i,f in enumerate(grid)]
    write(ROOT/'vegetation_latest.geojson',{'type':'FeatureCollection','features':features})
    write(ROOT/'index.json',{'dataset':DATASET,'method':METHOD,'cell_count':80,'latest_date':latest,'catalog_count':len(available),'archived_count':len(all_dates),'catalog_first':dates[0],'catalog_latest':dates[-1],'years':[{'year':y,'file':f'composites_{y}.json','dates':sorted(a)} for y,a in sorted(archive.items())]})
    print(f'{len(all_dates)} of {len(available)} catalog composites archived')
if __name__=='__main__':main()
