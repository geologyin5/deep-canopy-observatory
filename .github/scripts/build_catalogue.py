"""Build a public, allowlisted file catalogue from the prepared Pages directory."""
import json, re, sys
from pathlib import Path
from datetime import datetime, timezone

# Explicit public products only; never index checkpoints, raw inputs or work files.
RULES = [
 ('Rainfall', r'regional/(?:rainfall_\d{4}\.(?:csv|xlsx)|maps/(?:index\.json|grid\.geojson|daily_\d{4}\.json))'),
 ('Temperature', r'temperature/(?:index\.json|daily_\d{4}\.json|temperature_\d{4}\.(?:csv|xlsx))'),
 ('Soil moisture', r'soil_moisture/(?:index\.json|daily_\d{4}\.json|soil_moisture_\d{4}\.(?:csv|xlsx))'),
 ('Drought', r'drought/(?:index\.json|grid\.geojson|monthly_\d{4}\.json)'),
 ('River stage', r'hydrology/(?:stations\.json|all_stations_latest\.csv|\d{8}/(?:water_levels\.(?:csv|xlsx)|telemetry\.(?:csv|xlsx)|daily_\d{4}\.json|telemetry_recent\.json))'),
 ('Thermal anomalies', r'fires/(?:status\.json|fires_recent\.geojson|fires_\d{4}\.(?:csv|xlsx)|history/(?:index\.json|\d{4}-\d{2}\.(?:csv|xlsx|geojson)))'),
 ('MODIS vegetation', r'vegetation/(?:index\.json|composites_\d{4}\.json|vegetation_\d{4}\.(?:csv|xlsx)|vegetation_latest\.geojson)'),
 ('Landsat spectral', r'landsat/(?:index\.json|annual_\d{4}\.json|landsat_\d{4}\.(?:csv|xlsx)|landsat_latest\.geojson|series\.json)'),
 ('Canopy LAI and FPAR', r'earth_observation/lai/(?:index\.json|observations_\d{4}\.(?:json|csv|xlsx))'),
 ('Canopy productivity GPP', r'earth_observation/gpp/(?:index\.json|observations_\d{4}\.(?:json|csv|xlsx))'),
 ('Sentinel-1 radar', r'earth_observation/radar/(?:index\.json|observations_\d{4}\.(?:json|csv|xlsx))'),
 ('Historical CDR', r'cdr/region/(?:summary\.json|annual\.(?:csv|xlsx)|tiles\.geojson)'),
 ('CDR sensitivity', r'cdr/region/sensitivity\.(?:json|csv)'),
 ('Contemporary CDR', r'cdr/monitoring/(?:index\.json|20\d{2}(?:-Q[1-4])?/(?:summary\.json|tiles\.(?:csv|geojson)))'),
 ('CDR relationships', r'cdr_relationships/(?:index\.json|r\d{2}_c\d{2}\.json)'),
 ('Scientific reports', r'reports/(?:index\.json|\d{4}-\d{2}\.(?:json|csv))'),
]
RULES = [(name,re.compile(pattern)) for name,pattern in RULES]
REPO = 'https://github.com/geologyin5/deep-canopy-observatory'

def read(p):
    return json.loads(p.read_text(encoding='utf-8')) if p.is_file() else {}

def period_for(path):
    m=re.search(r'(?<!\d)(20\d{2}|19\d{2})(?:-Q[1-4]|-\d{2})?(?!\d)', path)
    return m.group() if m else 'All / metadata'

def build(public):
    data=public/'data'
    if not data.is_dir(): raise ValueError('Expected prepared public/data directory')
    revision=public/'source-revision.txt'
    revision=revision.read_text(encoding='utf-8').strip() if revision.is_file() else None
    if revision and not re.fullmatch(r'[0-9a-f]{40,64}',revision): raise ValueError('Invalid source revision')
    entries=[]
    station_names={str(s['code']):s['name'] for s in read(data/'hydrology/stations.json').get('stations',[])}
    for path in sorted(data.rglob('*')):
        if not path.is_file() or path.is_symlink(): continue
        rel=path.relative_to(data).as_posix()
        cat=next((name for name,rule in RULES if rule.fullmatch(rel)),None)
        if not cat: continue
        name=path.name
        if cat=='River stage' and len(path.relative_to(data).parts)==3:
            code=path.parent.name; name=f'{station_names.get(code,code)} ({code}) · {name}'
        if cat=='Contemporary CDR' and path.parent.name!='monitoring': name=f'{path.parent.name} · {name}'
        entries.append(dict(dataset=cat,name=name,period=period_for(rel),format=path.suffix[1:].upper(),url='data/'+rel,bytes=path.stat().st_size,kind='file'))
    historical=read(data/'cdr/region/summary.json'); method=historical.get('method_id')
    release=None
    if isinstance(method,str) and re.fullmatch(r'[0-9a-f]{16,64}',method):
        release=dict(url=REPO+'/releases/tag/cdr-rasters-'+method,method_id=method,tiles_done=historical.get('tiles_done'),tiles_total=historical.get('tiles_total'))
    mon=read(data/'cdr/monitoring/index.json')
    for item in mon.get('periods',[]):
        period=item.get('period','')
        if not re.fullmatch(r'20\d{2}(?:-Q[1-4])?',period): continue
        obj=read(data/'cdr/monitoring'/period/'tiles.geojson')
        for f in obj.get('features',[]):
            p=f.get('properties',{}); tile=p.get('tile_id',''); url=p.get('raster_url',''); digest=p.get('raster_digest','')
            if not re.fullmatch(r'r\d{2}_c\d{2}',tile): continue
            # Use the recorded URL only, validate repository and exact release/asset names.
            mid=mon.get('method_id',''); ver=mon.get('version','')
            if not isinstance(mid,str) or not re.fullmatch(r'[0-9a-f]{16,64}',mid): continue
            if not isinstance(ver,str) or not re.fullmatch(r'[A-Za-z0-9_-]+',ver): continue
            expected=f'{REPO}/releases/download/cdr-monitor-{mid}-{ver}-{period}/{tile}_monitor.tif'
            if url!=expected or not re.fullmatch(r'sha256:[0-9a-f]{64}',digest): continue
            entries.append(dict(dataset='Contemporary CDR',name=f'{period} · {tile} monitoring raster',period=period,format='GEOTIFF',url=url,bytes=None,kind='release_asset',digest=digest))
    entries.sort(key=lambda x:(x['dataset'],x['period'],x['name']))
    result=dict(schema_version=1,site_url='https://observatory.deepcanopystudio.com/',generated_utc=datetime.now(timezone.utc).isoformat(),source_revision=revision,entries=entries,historical_release=release)
    out=data/'catalogue';out.mkdir(exist_ok=True)
    (out/'index.json').write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,separators=(',',':')),encoding='utf-8')
    print(f'Catalogue: {len(entries)} public file/recorded raster links; no external API requests.')
    return result

if __name__=='__main__': build(Path(sys.argv[1] if len(sys.argv)>1 else 'public'))
