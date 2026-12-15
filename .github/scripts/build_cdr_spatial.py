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
