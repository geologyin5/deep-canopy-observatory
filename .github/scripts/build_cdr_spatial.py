"""Publish lightweight CDR map metadata and a bounded cache of original GeoTIFFs.

No scientific calculations are changed. Cache is optional; all processed tile
summaries remain available even if release assets cannot be downloaded.
"""
import json, re, subprocess, sys, tempfile, shutil
from pathlib import Path

public=Path(sys.argv[1])
out=public/'data/cdr/spatial'
out.mkdir(parents=True,exist_ok=True)
source=Path('data/cdr/region')
manifest={'method_id':None,'tiles':{},'cache_limit_bytes':48*1024*1024,'cache_bytes':0,'asset_status':'Unavailable'}
def write():
    (out/'index.json').write_text(json.dumps(manifest,allow_nan=False,separators=(',',':')),encoding='utf-8')
try:
    summary=json.loads((source/'summary.json').read_text())
    checkpoint=json.loads((source/'checkpoint.json').read_text())
    mid=summary['method_id']
    if not re.fullmatch(r'[0-9a-f]{16,64}',mid) or checkpoint['method_id']!=mid:
        raise ValueError('Method identifier mismatch')
    manifest['method_id']=mid
    for key,entry in checkpoint['tiles'].items():
        if not re.fullmatch(r'r\d{2}_c\d{2}',key): continue
        m=entry['metrics']; a=m['annual'].get('2024',{}); n=m['eligible_pixels']; count=a.get('count',0)
        manifest['tiles'][key]={'C0':m['sum_C0']/n if n else None,'RE':m['sum_R']/n if n else None,
            'C2024':a['sum_C']/count if count else None,'D2024':a['sum_D']/count if count else None,
            'R2024':a['sum_R']/count if count else None,'eligible_fraction':n/m['pixels'] if m['pixels'] else None,
            'observed_fraction_2024':count/n if n else None}
except Exception as exc:
    print('CDR map metadata unavailable:',exc); write(); sys.exit(0)
write()
tag='cdr-rasters-'+mid
try:
    proc=subprocess.run(['gh','release','view',tag,'--json','assets,url'],check=True,capture_output=True,text=True,timeout=60)
    assets=json.loads(proc.stdout)['assets']
    candidates={}
    for asset in assets:
        name=asset['name']
        match=re.search(r'(?<![A-Za-z0-9])r\d{2}_c\d{2}(?!\d)',name)
        if not match or not re.fullmatch(r'[A-Za-z0-9_.-]+\.tiff?',name,re.I): continue
        key=match.group()
        if key in manifest['tiles']: candidates.setdefault(key,[]).append(asset)
    for key,entries in candidates.items():
        if len(entries)!=1: continue
        a=entries[0]; name=a['name']
        url='https://github.com/geologyin5/deep-canopy-observatory/releases/download/'+tag+'/'+name
        manifest['tiles'][key]['asset_url']=url
        manifest['tiles'][key]['asset_name']=name
    manifest['asset_status']='Release metadata available'
    write()
    # Cache a bounded subset of original, unmodified GeoTIFFs for same-origin
    # browser access. Every remaining tile can be downloaded and opened locally.
    for key in sorted(candidates):
        entries=candidates[key]
        if len(entries)!=1: continue
        a=entries[0]; size=int(a.get('size',0))
        if size<=0 or manifest['cache_bytes']+size>manifest['cache_limit_bytes']: continue
        try:
            with tempfile.TemporaryDirectory() as tmp:
                subprocess.run(['gh','release','download',tag,'--pattern',a['name'],'--dir',tmp],check=True,capture_output=True,timeout=45)
                p=Path(tmp)/a['name']
                if p.stat().st_size!=size: raise ValueError('Asset size mismatch')
                with p.open('rb') as f:
                    if f.read(4) not in (b'II*\x00',b'MM\x00*',b'II+\x00',b'MM\x00+'): raise ValueError('Not a TIFF')
                dest=out/(key+'.tif'); shutil.copyfile(p,dest)
                manifest['tiles'][key]['local_url']='data/cdr/spatial/'+dest.name
                manifest['cache_bytes']+=size
                write()
        except Exception as exc: print('Optional raster cache skipped',key,str(exc)[:180])
except Exception as exc: print('Optional raster release unavailable:',str(exc)[:300])
write()
print('CDR spatial:',len(manifest['tiles']),'tile summaries;',sum('local_url' in t for t in manifest['tiles'].values()),'cached original rasters.')


# Contemporary cache: shared cap across periods, round-robin across the
# newest available periods. The complete release catalogue remains accessible.
# Verify each file against the monitoring archive's recorded SHA-256.
import hashlib
monroot=Path('data/cdr/monitoring')
monout=out/'monitoring'
monout.mkdir(exist_ok=True)
mon={'method_id':mid,'version':None,'cache_limit_bytes':32*1024*1024,'cache_bytes':0,'periods':{}}
def write_monitor():
    (monout/'index.json').write_text(json.dumps(mon,allow_nan=False,separators=(',',':')),encoding='utf-8')
try:
    mi=json.loads((monroot/'index.json').read_text())
    ver=mi['version']
    if mi['method_id']!=mid or not re.fullmatch(r'monitor-v1',ver):
        raise ValueError('Unsupported monitoring method or version')
    mon['version']=ver
    queues=[]
    for period in sorted(mi['periods'],key=lambda p:(p['start'],p['end_exclusive']),reverse=True):
        p=period['period']
        if not re.fullmatch(r'20\d{2}(?:-Q[1-4])?',p): continue
        try:
            sm=json.loads((monroot/p/'summary.json').read_text())
            if sm['method_id']!=mid or sm['monitor_version']!=ver or sm['period']!=p: continue
            geo=json.loads((monroot/p/'tiles.geojson').read_text())
            tag='cdr-monitor-'+mid+'-'+ver+'-'+p
            jobs=[]
            for f in geo['features']:
                prop=f['properties']; key=prop['tile_id']; digest=prop.get('raster_digest','')
                if not re.fullmatch(r'r\d{2}_c\d{2}',key) or not re.fullmatch(r'sha256:[0-9a-f]{64}',digest): continue
                name=key+'_monitor.tif'
                url='https://github.com/geologyin5/deep-canopy-observatory/releases/download/'+tag+'/'+name
                if prop.get('raster_url')!=url: continue
                jobs.append((p,tag,key,name,digest))
            mon['periods'][p]={}
            if jobs: queues.append(iter(sorted(jobs,key=lambda j:j[2])))
        except Exception as exc: print('Monitoring metadata skipped',p,str(exc)[:160])
    write_monitor()
    # At most 24 attempted downloads per build, to bound runtime and bandwidth.
    attempts=0
    while queues and attempts<24 and mon['cache_bytes']<mon['cache_limit_bytes']:
        next_queues=[]
        for q in queues:
            if attempts>=24 or mon['cache_bytes']>=mon['cache_limit_bytes']: break
            try: p,tag,key,name,digest=next(q)
            except StopIteration: continue
            next_queues.append(q); attempts+=1
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    subprocess.run(['gh','release','download',tag,'--pattern',name,'--dir',tmp],check=True,capture_output=True,timeout=30)
                    src=Path(tmp)/name; size=src.stat().st_size
                    if size<=0 or mon['cache_bytes']+size>mon['cache_limit_bytes']: continue
                    raw=src.read_bytes()
                    if raw[:4] not in (b'II*\x00',b'MM\x00*',b'II+\x00',b'MM\x00+') or 'sha256:'+hashlib.sha256(raw).hexdigest()!=digest: raise ValueError('Raster format or digest mismatch')
                    folder=monout/p; folder.mkdir(exist_ok=True)
                    dst=folder/name; shutil.copyfile(src,dst)
                    mon['periods'][p][key]={'local_url':'data/cdr/spatial/monitoring/'+p+'/'+name,'digest':digest}
                    mon['cache_bytes']+=size
                    write_monitor()
            except Exception as exc: print('Optional monitoring raster cache skipped',p,key,str(exc)[:160])
        queues=next_queues
except Exception as exc: print('Optional monitoring cache unavailable:',str(exc)[:240])
write_monitor()
print('Monitoring raster cache:',mon['cache_bytes'],'bytes across',len(mon['periods']),'periods.')
