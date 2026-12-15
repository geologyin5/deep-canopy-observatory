"""Publish tile-period CDR summaries; no Earth Engine calls or raster transfer."""
import json, math, re, sys
from pathlib import Path
from datetime import date

ROOT=Path('data/cdr')

def read(p): return json.loads(p.read_text(encoding='utf-8'))
def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(v,allow_nan=False,separators=(',',':')),encoding='utf-8')
def finite(x): return isinstance(x,(int,float)) and math.isfinite(x)
def year_bounds(y): return f'{y:04d}-01-01',f'{y+1:04d}-01-01'
def period_bounds(p):
    m=re.fullmatch(r'(20\d\d)(?:-Q([1-4]))?',p)
    if not m or int(m[1])<2025: raise ValueError('Invalid monitoring period')
    y=int(m[1]); q=int(m[2]) if m[2] else None
    if q is None: return year_bounds(y)
    return f'{y:04d}-{3*q-2:02d}-01',f'{y:04d}-{3*q+1:02d}-01' if q<4 else f'{y+1:04d}-01-01'
def climate_cell(poly,grid):
    points=poly[:-1]; x=sum(p[0] for p in points)/len(points); y=sum(p[1] for p in points)/len(points)
    for f in grid:
        ring=f['geometry']['coordinates'][0]; lo=min(p[0] for p in ring); hi=max(p[0] for p in ring); bot=min(p[1] for p in ring); top=max(p[1] for p in ring)
        if lo<=x<hi and bot<=y<top:
            return {'cell_index':f['properties']['cell_index'],'site_id':f['properties']['site_id'],'centroid':[x,y],'corners_within_cell':all(lo<=a<=hi and bot<=b<=top for a,b in points)}
    return {'cell_index':None,'site_id':None,'centroid':[x,y],'corners_within_cell':False}
def check_counts(n,e):
    if not isinstance(n,int) or not isinstance(e,int) or not 0<=n<=e: raise ValueError('Invalid CDR pixel counts')
def record(p,s,end,source,n,e,vals):
    check_counts(n,e)
    if date.fromisoformat(s)>=date.fromisoformat(end): raise ValueError('Invalid dates')
    if n and (not all(finite(v) for v in vals) or not -1<=vals[0]<=1 or not 0<=vals[1]<=1 or not 0<=vals[2]<=1): raise ValueError('Invalid CDR means')
    return {'period':p,'start':s,'end_exclusive':end,'source':source,'eligible_pixels':e,'observed_pixels':n,'coverage':n/e if e else None,**dict(zip(('C','D','R'),vals if n else [None]*3))}
def build(root,gridfile,out):
    cp=read(root/'region/checkpoint.json'); method=cp['method_id']; grid=read(gridfile)['features']; geom=read(root/'region/tiles.geojson')['features']
    if sorted(f['properties']['cell_index'] for f in grid)!=list(range(80)): raise ValueError('Unexpected grid')
    polys={f['properties']['tile_id']:f['geometry']['coordinates'][0] for f in geom}
    if set(polys)!=set(cp['tiles']): raise ValueError('Historical tile geometry/checkpoint mismatch')
    tiles={}
    for tid,v in sorted(cp['tiles'].items()):
        if not re.fullmatch(r'r\d{2}_c\d{2}',tid): raise ValueError('Invalid tile identifier')
        m=v['metrics']; e=m['eligible_pixels']; poly=polys[tid]; rec=[]
        for y,a in sorted(m['annual'].items()):
            n=a['count']; s,end=year_bounds(int(y)); rec.append(record(y,s,end,'historical',n,e,[a['sum_'+k]/n if n else None for k in ('C','D','R')]))
        tiles[tid]={'tile_id':tid,'polygon':poly,**climate_cell(poly,grid),'eligible_pixels':e,'records':rec}
    mon=root/'monitoring/index.json'; version=None
    if mon.exists():
        idx=read(mon); version=idx['version']
        if idx['method_id']!=method: raise ValueError('Monitoring index method mismatch')
        for item in idx['periods']:
            p=item['period']; s,end=period_bounds(p)
            if (s,end)!=(item['start'],item['end_exclusive']): raise ValueError('Period index mismatch')
            summary=read(root/'monitoring'/p/'summary.json')
            if summary['method_id']!=method or summary['monitor_version']!=version or summary['period']!=p or (summary['start'],summary['end_exclusive'])!=(s,end): raise ValueError('Monitoring summary mismatch')
            features=read(root/'monitoring'/p/'tiles.geojson')['features']
            if len(features)!=item['tiles_done'] or len({f['properties']['tile_id'] for f in features})!=len(features): raise ValueError('Monitoring feature count mismatch')
            for f in features:
                a=f['properties']; tid=a['tile_id']; tile=tiles[tid]
                if a['eligible_pixels']!=tile['eligible_pixels'] or f['geometry']['coordinates'][0]!=tile['polygon']: raise ValueError('Monitoring geometry or eligibility mismatch')
                tile['records'].append(record(p,s,end,'contemporary',a['observed_pixels'],a['eligible_pixels'],[a['mean_'+k] for k in ('C','D','R')]))
    index=[]
    for tid,t in tiles.items():
        t['records'].sort(key=lambda r:(r['source'],r['start'],r['period']))
        write(out/(tid+'.json'),t); index.append({k:v for k,v in t.items() if k not in ('records','polygon')})
    write(out/'index.json',{'method_id':method,'monitor_version':version,'tiles_total':624,'tiles':index,'matching':'Tile corner centroid selects nearest containing 0.25° grid cell. Tile may cross cell boundary; no pixel-level climate downscaling.'})
    print(f'Published CDR relationship records for {len(index)} historical tiles.')
if __name__=='__main__':
    build(ROOT,Path('data/regional/maps/grid.geojson'),Path(sys.argv[1] if len(sys.argv)>1 else 'public/data/cdr_relationships'))
