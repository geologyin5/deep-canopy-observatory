"""Immutable matched-support reference rasters and incremental monitoring derivation.
Uses existing historical observations and archived monitoring rasters; no EE calls here.
"""
import json, re, sys
from pathlib import Path
import numpy as np
import rasterio
from rasterio.io import MemoryFile
from affine import Affine
import cdr_reference as study
import archive_cdr_rasters as archive

KEYS=[w['id'] for w in study.WINDOWS]
HIST=('common','C_2024','nE','water')+tuple(k+'_'+b for k in KEYS for b in ('C0','nH','RH','RE'))
MON=('common','C','observations')+tuple(k+'_'+b for k in KEYS for b in ('C0','D','R'))
ROOT=Path('data/cdr/reference-monitoring')

def pack(t,arrays,names,tags):
    with MemoryFile() as mem:
        with mem.open(driver='GTiff',width=t['w'],height=t['h'],count=len(names),dtype='float32',crs='EPSG:32620',transform=Affine(30,0,t['x'],0,-30,t['y']),nodata=-9999,compress='deflate',predictor=3) as ds:
            ds.write(np.where(np.isfinite(arrays),arrays,-9999).astype('float32'))
            ds.descriptions=names;ds.update_tags(**tags)
        return mem.read()

def read(data,t,names,tags):
    with MemoryFile(data) as mem,mem.open() as ds:
        if ds.descriptions!=names or ds.crs!=rasterio.crs.CRS.from_epsg(32620) or (ds.width,ds.height)!=(t['w'],t['h']) or not ds.transform.almost_equals(Affine(30,0,t['x'],0,-30,t['y']),precision=1e-6) or ds.nodata!=-9999 or any(ds.tags().get(k)!=v for k,v in tags.items()):
            raise ValueError('Reference raster schema, grid or provenance mismatch')
        return ds.read(masked=True).astype(float).filled(np.nan)

def release(gh,tag,desc):
    r=gh.s.get(gh.base+'/releases/tags/'+tag,timeout=(15,60))
    if r.status_code==200:return r.json()
    if r.status_code!=404:raise RuntimeError('Reference release lookup failed')
    return gh.request('POST','/releases',json={'tag_name':tag,'target_commitish':'main','name':desc,'body':'Experimental matched-support CDR products. All four windows share the intersection of eligible pixels. Original CDR archives are unchanged. EPSG:32620, 30 m, NoData -9999. Versioned immutable individual assets.','draft':False,'prerelease':True,'make_latest':'false'}).json()

def download(gh,a,digest):
    if not a or a.get('digest')!=digest or not 0<a['size']<=25_000_000:raise ValueError('Missing or invalid raster asset')
    raw=gh.request('GET',f"/releases/assets/{a['id']}",headers={'Accept':'application/octet-stream'}).content
    if len(raw)!=a['size'] or archive.sha(raw)!=digest:raise ValueError('Raster digest mismatch')
    return raw

def put(gh,rel,name,raw):
    # Never replace an existing release asset.
    a=gh.assets(rel).get(name)
    if a:
        if a.get('digest')!=archive.sha(raw):raise ValueError('Existing reference raster differs; not overwritten')
        return a
    return gh.upload(rel,name,raw,'reference study '+study.VERSION)

def historical_arrays(m,years):
    y=np.asarray(years);c=m['C'];e=(y>=2014)&(y<=2024);common=m['eligible'].copy();refs=[]
    for p in study.WINDOWS:
        h=(y>=p['start'])&(y<=p['end']);ref=study.average(c[h]);nh=np.isfinite(c[h]).sum(axis=0)
        common&=(nh>=p['min_obs'])&(ref>=.5)
        refs.append((h,ref,nh))
    arrays=[common.astype(float),np.where(common,c[y==2024][0],np.nan),m['nE'],m['water']]
    for h,ref,nh in refs:
        safe=np.where(common,ref,np.nan);r=np.clip(c/safe,0,1)
        arrays.extend([safe,nh,study.average(r[h]),study.average(r[e])])
    return np.stack(arrays),common

def archive_historical(t,m,years,refs,method):
    gh=archive.GitHub();tag='cdr-reference-'+method+'-'+study.VERSION
    rel=release(gh,tag,'CDR reference-duration rasters · '+study.VERSION)
    a,common=historical_arrays(m,years)
    if int(common.sum())!=refs['common_pixels']:raise ValueError('Historical common-mask mismatch')
    tags={'method_id':method,'reference_study_version':study.VERSION,'tile_id':t['id']}
    raw=pack(t,a,HIST,tags); decoded=read(raw,t,HIST,tags)
    if not np.allclose(decoded,a,equal_nan=True,atol=2e-7,rtol=1e-6):raise ValueError('Reference raster roundtrip mismatch')
    obj=put(gh,rel,t['id']+'_reference.tif',raw)
    return {'raster_url':obj['browser_download_url'],'raster_digest':obj['digest']}

def monitoring_arrays(hist,source):
    common=hist[0]==1
    if np.any(common & (source[6]!=1)):raise ValueError('Common mask outside original monitoring eligibility')
    valid=common&np.isfinite(source[3])&(source[3]>=-1)&(source[3]<=1)&np.isfinite(source[2])&(source[2]>=1)
    c=np.where(valid,source[3],np.nan);arrays=[common.astype(float),c,source[2]]
    for i in range(len(KEYS)):
        ref=hist[4+i*4]
        if np.any(common&(~np.isfinite(ref)|(ref<.5)|(ref>1))):raise ValueError('Invalid reference')
        safe=np.where(valid,ref,np.nan);d=np.minimum(safe,np.maximum(0,safe-c));r=(safe-d)/safe
        if not np.allclose(r,np.clip(c/safe,0,1),equal_nan=True,atol=1e-12,rtol=0):raise ValueError('CDR formula mismatch')
        arrays.extend([np.where(common,ref,np.nan),d,r])
    return np.stack(arrays)

def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,allow_nan=False,separators=(',',':')));tmp.replace(path)

def main(limit=8):
    cp=json.loads(Path('data/cdr/region/checkpoint.json').read_text());method=cp['method_id']
    ref_tag='cdr-reference-'+method+'-'+study.VERSION
    candidates={k:v for k,v in cp['tiles'].items() if v.get('reference_study',{}).get('version')==study.VERSION and v['reference_study'].get('raster_digest')}
    if not candidates:print('No reference rasters yet');return
    gh=archive.GitHub();ref_release=gh.request('GET','/releases/tags/'+ref_tag).json();refs=gh.assets(ref_release)
    mi=json.loads(Path('data/cdr/monitoring/index.json').read_text())
    if mi['method_id']!=method or mi['version']!='monitor-v1':raise ValueError('Monitoring method mismatch')
    count=0
    for p in sorted(mi['periods'],key=lambda x:x['start'],reverse=True):
        period=p['period']
        if not re.fullmatch(r'20\d{2}(?:-Q[1-4])?',period):continue
        path=ROOT/(period+'.json')
        d=json.loads(path.read_text()) if path.exists() else {}
        if d.get('version')!=study.VERSION or d.get('method_id')!=method:d={'method_id':method,'version':study.VERSION,'period':period,'start':p['start'],'end_exclusive':p['end_exclusive'],'tiles_total':p['tiles_total'],'tiles':{}}
        geo=json.loads((Path('data/cdr/monitoring')/period/'tiles.geojson').read_text())
        todo=[]
        for f in geo['features']:
            prop=f['properties'];tid=prop['tile_id']
            if tid not in candidates:continue
            rr=candidates[tid]['reference_study'];old=d['tiles'].get(tid,{})
            if old.get('source_digest')==prop.get('raster_digest') and old.get('reference_digest')==rr['raster_digest']:continue
            todo.append((f,rr))
        if not todo:continue
        mon_tag='cdr-monitor-'+method+'-'+mi['version']+'-'+period
        original=gh.assets(gh.request('GET','/releases/tags/'+mon_tag).json())
        tag='cdr-reference-monitor-'+method+'-'+study.VERSION+'-'+period
        dest=release(gh,tag,'Matched-reference CDR monitoring · '+period)
        for f,rr in todo:
            if count>=limit:return
            prop=f['properties'];tid=prop['tile_id'];t=candidates[tid]['tile'];tags={'method_id':method,'reference_study_version':study.VERSION,'tile_id':tid}
            h=read(download(gh,refs.get(tid+'_reference.tif'),rr['raster_digest']),t,HIST,tags)
            source=read(download(gh,original.get(tid+'_monitor.tif'),prop['raster_digest']),t,('NDVI','NBR','observations','C','D','R','eligible'),{'method_id':method,'monitor_version':'monitor-v1','period':period,'reference_digest':prop['reference_digest']})
            a=monitoring_arrays(h,source);n=int(np.isfinite(a[1]).sum());common=int((a[0]==1).sum())
            if common!=rr['common_pixels']:raise ValueError('Reference count mismatch')
            meta={**tags,'period':period,'source_digest':prop['raster_digest'],'reference_digest':rr['raster_digest']}
            raw=pack(t,a,MON,meta);b=read(raw,t,MON,meta)
            if not np.allclose(a,b,equal_nan=True,atol=2e-7,rtol=1e-6):raise ValueError('Monitoring raster roundtrip mismatch')
            obj=put(gh,dest,tid+'_reference_monitor.tif',raw)
            rows={}
            for i,key in enumerate(KEYS):
                r=a[5+3*i];valid=np.isfinite(r);rows[key]={'mean_C':float(a[1][valid].mean()) if n else None,'mean_D':float(a[4+3*i][valid].mean()) if n else None,'mean_R':float(r[valid].mean()) if n else None,'fraction_ge_095':float((r[valid]>=.95).mean()) if n else None}
            d['tiles'][tid]={'geometry':f['geometry'],'pixels':int(a[0].size),'eligible_pixels':common,'observed_pixels':n,'observed_fraction':n/common if common else None,'mean_observations':float(a[2][np.isfinite(a[1])].mean()) if n else None,'scenarios':rows,'raster_url':obj['browser_download_url'],'raster_digest':obj['digest'],'source_digest':prop['raster_digest'],'reference_digest':rr['raster_digest']}
            save(path,d);count+=1;print(period,tid,'matched-reference monitoring archived',flush=True)
    print('Matched monitoring tiles added:',count)

if __name__=='__main__':main()
