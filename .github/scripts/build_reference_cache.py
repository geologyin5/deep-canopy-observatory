"""Publish verified alternative-reference raster assets with the static website.

This uses no satellite requests and never modifies the scientific archive.
Historical and monitoring periods share a bounded cache; every cache entry
is checked against the SHA-256 recorded at calculation time.
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

LIMIT=192*1024*1024
MAX_ASSET=25_000_000
MAX_ATTEMPTS=256
REPO='geologyin5/deep-canopy-observatory'
HEX=re.compile(r'[0-9a-f]{16}\Z')
TILE=re.compile(r'r\d{2}_c\d{2}\Z')
PERIOD=re.compile(r'20\d{2}(?:-Q[1-4])?\Z')
DIGEST=re.compile(r'sha256:[0-9a-f]{64}\Z')

def read(path):
    return json.loads(path.read_text(encoding='utf-8'))

def save(path,obj):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(obj,allow_nan=False,separators=(',',':')),encoding='utf-8')
    tmp.replace(path)

def candidate(period,tid,t,method,version):
    if not TILE.fullmatch(tid) or not DIGEST.fullmatch(t.get('raster_digest') or ''): return None
    if period=='2024':
        tag=f'cdr-reference-{method}-{version}'; name=tid+'_reference.tif'
    else:
        if not PERIOD.fullmatch(period):return None
        tag=f'cdr-reference-monitor-{method}-{version}-{period}'; name=tid+'_reference_monitor.tif'
    url=f'https://github.com/{REPO}/releases/download/{tag}/{name}'
    if t.get('raster_url')!=url:return None
    return dict(period=period,tile=tid,tag=tag,name=name,digest=t['raster_digest'],url=url)

def round_robin(groups):
    queues=deque(deque(g) for g in groups if g)
    while queues:
        q=queues.popleft()
        yield q.popleft()
        if q:queues.append(q)

def verify(raw,digest):
    return 0<len(raw)<=MAX_ASSET and raw[:4] in (b'II*\x00',b'MM\x00*',b'II+\x00',b'MM\x00+') and 'sha256:'+hashlib.sha256(raw).hexdigest()==digest

def retrieve(j,tmp):
    target=tmp/j['period']/j['tile']
    target.mkdir(parents=True,exist_ok=True)
    subprocess.run(['gh','release','download',j['tag'],'--repo',REPO,'--pattern',j['name'],'--dir',str(target)],check=True,capture_output=True,timeout=45)
    file=target/j['name']
    if file.stat().st_size>MAX_ASSET or not verify(file.read_bytes(),j['digest']):raise ValueError('Raster digest or format mismatch')
    return file

def main(public,source=Path('data/cdr')):
    out=public/'data/cdr/spatial/reference';out.mkdir(parents=True,exist_ok=True)
    result={'method_id':None,'version':None,'cache_limit_bytes':LIMIT,'cache_bytes':0,'available_assets':0,'cached_assets':0,'historical':{},'monitoring':{},'status':'Awaiting reference calculations'}
    path=out/'index.json';save(path,result)
    try:
        summary=read(source/'region/summary.json')
        if not (source/'region/reference-study.json').exists():return result
        study=read(source/'region/reference-study.json')
        mid,version=study['method_id'],study['version']
        if not HEX.fullmatch(mid) or not HEX.fullmatch(version) or mid!=summary['method_id']:raise ValueError('Reference method/version mismatch')
        result.update(method_id=mid,version=version,status='Building cache')
        hist=[j for tid,t in sorted(study['tiles'].items()) if (j:=candidate('2024',tid,t,mid,version))]
        groups=[hist]
        for f in sorted((source/'reference-monitoring').glob('*.json'),reverse=True):
            period=f.stem
            if not PERIOD.fullmatch(period):continue
            try:
                d=read(f)
                if d['method_id']!=mid or d['version']!=version or d['period']!=period:continue
                result['monitoring'][period]={}
                groups.append([j for tid,t in sorted(d['tiles'].items()) if (j:=candidate(period,tid,t,mid,version))])
            except (ValueError,KeyError,TypeError) as e:print('Skipping mismatched monitoring manifest',period,type(e).__name__)
        result['available_assets']=sum(map(len,groups))
        jobs=list(round_robin(groups))[:MAX_ATTEMPTS]
        # Small batches bound temporary disk consumption and deployment size.
        with tempfile.TemporaryDirectory() as tmp,ThreadPoolExecutor(max_workers=6) as pool:
            tmp=Path(tmp)
            for offset in range(0,len(jobs),6):
                if result['cache_bytes']>=LIMIT:break
                batch=jobs[offset:offset+6]
                futures=[pool.submit(retrieve,j,tmp) for j in batch]
                for j,future in zip(batch,futures):
                    try:
                        f=future.result();size=f.stat().st_size
                        if result['cache_bytes']+size>LIMIT:
                            f.unlink();continue
                        dest=out/j['period']/j['name'];dest.parent.mkdir(exist_ok=True)
                        shutil.move(str(f),dest)
                        entry={'digest':j['digest'],'local_url':dest.relative_to(public).as_posix()}
                        bucket=result['historical'] if j['period']=='2024' else result['monitoring'][j['period']]
                        bucket[j['tile']]=entry
                        result['cache_bytes']+=size;result['cached_assets']+=1
                    except Exception as exc:
                        print('Reference cache skipped',j['period'],j['tile'],type(exc).__name__,flush=True)
                save(path,result)
        result['status']='Complete' if result['cached_assets']==result['available_assets'] else 'Partial browser cache; archive remains available'
    except Exception as exc:
        result['status']='Cache incomplete: '+type(exc).__name__
        print('Reference cache build:',type(exc).__name__,flush=True)
    finally:
        save(path,result)
        print('Reference raster cache:',result['cached_assets'],'/',result['available_assets'],'assets;',result['cache_bytes'],'bytes',flush=True)
    return result

def self_test():
    raw=b'II*\x00test';d='sha256:'+hashlib.sha256(raw).hexdigest()
    mid='a'*16;v='b'*16
    t={'raster_digest':d,'raster_url':f'https://github.com/{REPO}/releases/download/cdr-reference-{mid}-{v}/r00_c00_reference.tif'}
    assert verify(raw,d) and not verify(raw+'x'.encode(),d)
    assert candidate('2024','r00_c00',t,mid,v)['name']=='r00_c00_reference.tif'
    assert candidate('2024','../r00_c00',t,mid,v) is None
    assert list(round_robin([[1,2,3],[4,5],[6]]))==[1,4,6,2,5,3]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);src=root/'source';(src/'region').mkdir(parents=True)
        (src/'region/summary.json').write_text(json.dumps({'method_id':mid}))
        r=main(root/'public',src)
        assert r['cached_assets']==0 and r['status']=='Awaiting reference calculations'
        assert (root/'public/data/cdr/spatial/reference/index.json').exists()
    print('Reference cache self-test passed.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('public',nargs='?',default='public');p.add_argument('--self-test',action='store_true');a=p.parse_args()
    if a.self_test:self_test()
    else:main(Path(a.public))
