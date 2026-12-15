"""Build a verified same-origin browser cache for archived landscape GeoTIFFs."""
import json,hashlib,re,subprocess,tempfile,shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
REPO='geologyin5/deep-canopy-observatory'
LIMIT=192*1024*1024
MAX_ASSET=10_000_000
def valid(raw,digest):return 0<len(raw)<=MAX_ASSET and raw[:4] in (b'II*\x00',b'MM\x00*') and 'sha256:'+hashlib.sha256(raw).hexdigest()==digest
def save(p,d):
    p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,separators=(',',':')),encoding='utf-8')
def main():
    public=Path('public');out=public/'data/cdr/landscape/native-cache';out.mkdir(parents=True,exist_ok=True)
    result=dict(schema='mapbiomas-native-v1',method_id=None,version=None,tiles={},bytes=0,available=0,status='Awaiting native landscape archive')
    try:
        src=Path('data/cdr/landscape/native-index.json')
        if not src.exists():return
        d=json.loads(src.read_text());mid,v=d['method_id'],d['version']
        if not re.fullmatch('[0-9a-f]{16}',mid) or not re.fullmatch('[0-9a-f]{16}',v) or d['schema']!=result['schema']:raise ValueError('Invalid archive identity')
        result.update(method_id=mid,version=v,available=len(d['tiles']))
        tag=f'cdr-landscape-native-{mid}-{v}'
        def retrieve(item,tmp):
            tid,a=item;name=tid+'_landscape.tif'
            if not re.fullmatch(r'r\d{2}_c\d{2}',tid) or a['url']!=f'https://github.com/{REPO}/releases/download/{tag}/{name}' or not 0<a['bytes']<=MAX_ASSET:raise ValueError('Invalid asset')
            dest=tmp/tid;dest.mkdir()
            subprocess.run(['gh','release','download',tag,'--repo',REPO,'--pattern',name,'--dir',str(dest)],check=True,capture_output=True,timeout=60)
            p=dest/name;raw=p.read_bytes()
            if len(raw)!=a['bytes'] or not valid(raw,a['digest']):raise ValueError('Digest mismatch')
            return tid,a,p
        with tempfile.TemporaryDirectory() as tmp,ThreadPoolExecutor(max_workers=6) as pool:
            items=sorted(d['tiles'].items());tmp=Path(tmp)
            for i in range(0,len(items),6):
                if result['bytes']>=LIMIT:break
                for future in [pool.submit(retrieve,item,tmp) for item in items[i:i+6]]:
                    try:
                        tid,a,p=future.result()
                        if result['bytes']+a['bytes']>LIMIT:continue
                        dest=out/p.name;shutil.move(str(p),dest)
                        result['tiles'][tid]={'local_url':dest.relative_to(public).as_posix(),'digest':a['digest']}
                        result['bytes']+=a['bytes']
                    except Exception as exc:print('Native landscape cache skipped:',type(exc).__name__,flush=True)
        result['status']='Complete' if len(result['tiles'])==result['available'] else 'Partial browser cache; GeoTIFF archive remains downloadable'
    except Exception as exc:result['status']='Cache incomplete: '+type(exc).__name__
    finally:
        save(out/'index.json',result);print('Landscape raster cache:',len(result['tiles']),'/',result['available'],flush=True)
if __name__=='__main__':main()
