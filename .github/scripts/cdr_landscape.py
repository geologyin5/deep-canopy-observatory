"""MapBiomas landscape comparisons on the existing CDR pixel grid.

Independent classification, shared Landsat inputs. No change to primary CDR.
Classification 10.0/v1 is pinned (1985–2024); no extrapolation.
"""
import hashlib,json
from pathlib import Path
import numpy as np
from scipy.ndimage import distance_transform_edt
import cdr_reference as ref

ASSET='projects/mapbiomas-public/assets/brazil/lulc/v1'
HUMAN=[9,14,15,18,19,20,21,24,30,31,35,36,39,40,41,46,47,48,62,75]
KNOWN=[1,3,4,5,6,9,10,11,12,13,14,15,18,19,20,21,22,23,24,25,26,29,30,31,32,33,35,36,39,40,41,46,47,48,49,50,62,75]
FOREST=[3,6] # deliberately narrow Amazon classes
GROUPS={
 'cover': ['forest_formation','floodable_forest','human_modified','other_mapped','unknown'],
 'transition':['persistent_forest_endpoints','human_to_forest','forest_to_human','other_known','unknown'],
 'edge':['within_90','90_to_120','120_to_300','300_to_500','beyond_500','edge_unknown','not_target_forest']
}
FIELDS=['pixels','eligible','observed','sum_C','sum_D','sum_R','below_095']
CONFIG=dict(schema=1,asset=ASSET,collection_id=10.0,version='v1',classification_years=[1990,2024],fixed_year=1990,
            human=HUMAN,known=KNOWN,forest=FOREST,edges_m=[90,120,300,500],halo_pixels=18,
            reference_study_version=ref.VERSION,groups=GROUPS,fields=FIELDS)
VERSION=hashlib.sha256(json.dumps(CONFIG,sort_keys=True).encode()).hexdigest()[:16]
ROOT=Path('data/cdr/landscape')/VERSION
HALO=18
def save(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True);p=path.with_suffix('.tmp')
    p.write_text(json.dumps(obj,allow_nan=False,separators=(',',':')),encoding='utf-8');p.replace(path)
def completed(t,method):
    p=ROOT/(t['id']+'.json')
    try:
        d=json.loads(p.read_text())
        return d['method_id']==method and d['version']==VERSION and d['tile']==t
    except (OSError,ValueError,KeyError):return False

def fetch_classes(t,years,reader):
    import ee
    collection=ee.ImageCollection(ASSET).filter(ee.Filter.eq('collection_id',10.0)).filter(ee.Filter.eq('version','v1'))
    # Check uniqueness and availability instead of using an empty image or silently switching collections.
    col=collection.filter(ee.Filter.inList('year',list(years)))
    available=col.aggregate_array('year').getInfo()
    if sorted(available)!=sorted(years):raise ValueError('Pinned MapBiomas annual image catalogue incomplete or duplicated')
    padded=dict(t,x=t['x']-HALO*30,y=t['y']+HALO*30,w=t['w']+2*HALO,h=t['h']+2*HALO)
    chunks=[]
    for i in range(0,len(years),12):
        ys=years[i:i+12];names=['class_'+str(y) for y in ys]
        im=ee.Image.cat(*[ee.Image(collection.filter(ee.Filter.eq('year',int(y))).first()).select('classification').rename(n) for y,n in zip(ys,names)])
        raw=reader(im,names,padded)
        if np.any(np.isfinite(raw)&((raw!=np.floor(raw))|(raw<0)|(raw>255))):raise ValueError('Noncategorical land cover')
        chunks.append(np.where(np.isfinite(raw),raw,0).astype(np.uint8))
    return np.concatenate(chunks)

def distances(mask):
    if not mask.any():return np.full(mask.shape,np.inf)
    return distance_transform_edt(~mask,sampling=30)

def classify(raw):
    forest=np.isin(raw,FOREST);human=np.isin(raw,HUMAN);known=np.isin(raw,KNOWN)
    cover=np.full(raw.shape,4,dtype=np.uint8);cover[known]=3;cover[human]=2;cover[raw==3]=0;cover[raw==6]=1
    # Distance to explicitly human-modified pixels, not water or natural grassland.
    # Halo exceeds 500m, preventing tile-boundary artefacts. Unknown within 500m
    # means a non-edge assignment cannot be established.
    hd=distances(human);ud=distances(~known)
    edge=np.full(raw.shape,6,dtype=np.uint8);edge[forest]=5
    edge[forest&(hd>500)&(ud>500)]=4
    for i,(a,b) in enumerate(zip([-1,90,120,300],[90,120,300,500])):
        edge[forest&(hd>a)&(hd<=b)&(ud>=hd)]=i
    return cover,edge

def transitions(a,b):
    known=np.isin(a,KNOWN)&np.isin(b,KNOWN);af=np.isin(a,FOREST);bf=np.isin(b,FOREST)
    out=np.full(a.shape,4,dtype=np.uint8);out[known]=3
    out[known&af&bf]=0;out[known&np.isin(a,HUMAN)&bf]=1;out[known&af&np.isin(b,HUMAN)]=2
    return out

def summary(group,labels,eligible,c,d,r):
    rows=[]
    for i in range(len(labels)):
        mask=group==i;ok=mask&eligible;valid=ok&np.isfinite(c)&np.isfinite(d)&np.isfinite(r)
        rows.append([int(mask.sum()),int(ok.sum()),int(valid.sum()),float(c[valid].sum()),float(d[valid].sum()),float(r[valid].sum()),int((r[valid]<.95).sum())])
    if sum(x[0] for x in rows)!=group.size:raise ValueError('Group partition mismatch')
    return rows

def calculate(t,m,years,raw,method):
    years=list(years);crop=(slice(HALO,-HALO),slice(HALO,-HALO))
    if raw.shape!=(len(years),t['h']+2*HALO,t['w']+2*HALO):raise ValueError('Classification grid mismatch')
    mapped=[tuple(a[crop] for a in classify(x)) for x in raw]
    lc=raw[:,HALO:-HALO,HALO:-HALO];origin=lc[years.index(1990)]
    c=m['C'];common=m['eligible'].copy();refs={}
    for p in ref.WINDOWS:
        h=[i for i,y in enumerate(years) if p['start']<=y<=p['end']]
        v=ref.average(c[h]);common&=(np.isfinite(c[h]).sum(axis=0)>=p['min_obs'])&(v>=.5);refs[p['id']]=v
    configs={'original':(m['eligible'],m['C0']),**{key:(common,v) for key,v in refs.items()}}
    result={}
    for key,(eligible,reference) in configs.items():
        safe=np.where(eligible,reference,np.nan)
        series={}
        for i,y in enumerate(years):
            d=np.minimum(safe,np.maximum(0,safe-c[i]));r=(safe-d)/safe
            if not np.allclose(r,np.clip(c[i]/safe,0,1),equal_nan=True,atol=1e-12,rtol=0):raise ValueError('CDR equation mismatch')
            if key=='original' and not np.allclose(r,m['R'][i],equal_nan=True,atol=1e-12,rtol=0):raise ValueError('Original R mismatch')
            groups={'fixed_cover':(mapped[0][0],'cover'),'annual_cover':(mapped[i][0],'cover'),
                    'fixed_edge':(mapped[0][1],'edge'),'annual_edge':(mapped[i][1],'edge'),
                    'transition':(transitions(origin,lc[i]),'transition')}
            series[str(y)]={k:summary(g,GROUPS[typ],eligible,c[i],d,r) for k,(g,typ) in groups.items()}
        result[key]=series
    return dict(method_id=method,version=VERSION,tile=t,years=years,reference_version=ref.VERSION,series=result)


# Native archive is separate from the existing statistics version. No CDR masks
# or reference selection are applied to the independent landscape maps.
NATIVE_SCHEMA='mapbiomas-native-v1'
NATIVE_ROOT=Path('data/cdr/landscape/native')/VERSION
def native_record(t,method):
    p=NATIVE_ROOT/(t['id']+'.json')
    try:
        d=json.loads(p.read_text())
        if d['schema']==NATIVE_SCHEMA and d['version']==VERSION and d['method_id']==method and d['tile']==t and d['years']==list(range(1990,2025)) and d['digest'].startswith('sha256:'):return d
    except (OSError,ValueError,KeyError,TypeError):pass
    return None

def native_arrays(t,years,raw):
    if list(years)!=list(range(1990,2025)) or raw.shape!=(35,t['h']+2*HALO,t['w']+2*HALO):raise ValueError('Native classification grid mismatch')
    lc=raw[:,HALO:-HALO,HALO:-HALO]
    edges=np.stack([classify(a)[1][HALO:-HALO,HALO:-HALO] for a in raw])
    return np.concatenate([lc,edges]).astype(np.uint8)

def check_native_counts(t,years,arr,stats):
    # Check agreement with the archived class counts, including fixed masks
    # and transitions. Counts alone cannot prove historical spatial identity.
    raw=arr[:35];origin=raw[0];edges=arr[35:]
    for i,y in enumerate(years):
        def cover(a):
            out=np.full(a.shape,4,dtype=np.uint8);out[np.isin(a,KNOWN)]=3
            out[np.isin(a,HUMAN)]=2;out[a==3]=0;out[a==6]=1
            return out
        groups={'fixed_cover':cover(origin),'annual_cover':cover(raw[i]),'fixed_edge':edges[0],
                'annual_edge':edges[i],'transition':transitions(origin,raw[i])}
        for key,a in groups.items():
            rows=stats['series']['original'][str(y)][key]
            counts=np.bincount(a.ravel(),minlength=len(rows)).tolist()
            if counts!=[v[0] for v in rows]:raise ValueError('Native classification counts differ from existing landscape summary')

def archive_native(t,years,raw,method,stats):
    if native_record(t,method):return
    from rasterio.io import MemoryFile
    from affine import Affine
    import archive_cdr_rasters as archive
    arr=native_arrays(t,years,raw)
    check_native_counts(t,years,arr,stats)
    bands=tuple([f'class_{y}' for y in years]+[f'edge_{y}' for y in years])
    tags=dict(method_id=method,landscape_version=VERSION,native_schema=NATIVE_SCHEMA,tile_id=t['id'])
    transform=Affine(30,0,t['x'],0,-30,t['y'])
    # 0 is retained as the unknown raw-class code, not converted into an
    # artificial known class. Edge values 0..6 are all legitimate.
    with MemoryFile() as mem:
        with mem.open(driver='GTiff',width=t['w'],height=t['h'],count=len(bands),dtype='uint8',
                      crs='EPSG:32620',transform=transform,compress='deflate',interleave='band') as ds:
            ds.write(arr);ds.descriptions=bands;ds.update_tags(**tags)
        blob=mem.read()
    with MemoryFile(blob) as mem,mem.open() as ds:
        if ds.descriptions!=bands or ds.crs.to_epsg()!=32620 or ds.transform!=transform or not np.array_equal(ds.read(),arr):raise ValueError('Native raster roundtrip mismatch')
    gh=archive.GitHub();tag=f'cdr-landscape-native-{method}-{VERSION}'
    response=gh.s.get(gh.base+'/releases/tags/'+tag,timeout=(15,60))
    if response.status_code==200:rel=response.json()
    elif response.status_code==404:
        rel=gh.request('POST','/releases',json={'tag_name':tag,'target_commitish':'main','name':'CDR landscape native classification · '+VERSION,'body':'MapBiomas Collection 10.0/v1, 1990–2024, EPSG:32620, 30 m. Bands 1–35 raw MapBiomas categories, 36–70 human-edge distance classes. Unknown raw categories are retained. Immutable per-tile GeoTIFFs; no CDR values. See Scientific Documentation.','draft':False,'prerelease':True,'make_latest':'false'}).json()
    else:raise RuntimeError('Native release lookup failed')
    name=t['id']+'_landscape.tif';digest=archive.sha(blob)
    a=gh.assets(rel).get(name)
    if a:
        if a.get('digest')!=digest:raise ValueError('Existing native raster differs; never overwritten')
    else:a=gh.upload(rel,name,blob,'MapBiomas native '+VERSION)
    save(NATIVE_ROOT/(t['id']+'.json'),dict(schema=NATIVE_SCHEMA,method_id=method,version=VERSION,tile=t,years=list(years),bands=list(bands),digest=digest,bytes=len(blob),url=a['browser_download_url']))
    print(t['id'],'native landscape raster archived',flush=True)

def backfill_native(method,done,years,reader,max_tiles=2):
    # Previously classified tiles need only MapBiomas, not Landsat or JRC.
    pending=[v['tile'] for _,v in sorted(done.items()) if completed(v['tile'],method) and not native_record(v['tile'],method)]
    for t in pending[:max_tiles]:
        try:
            stats=json.loads((ROOT/(t['id']+'.json')).read_text())
            raw=fetch_classes(t,list(years),reader)
            archive_native(t,years,raw,method,stats)
        except Exception as exc:
            print(t['id'],'native backfill pending:',type(exc).__name__,flush=True)

def publish_native(method,plan,done):
    records={}
    for tid,v in sorted(done.items()):
        if completed(v['tile'],method):
            d=native_record(v['tile'],method)
            if d:records[tid]=d
    save(Path('data/cdr/landscape/native-index.json'),dict(schema=NATIVE_SCHEMA,method_id=method,version=VERSION,tiles=records,tiles_archived=len(records),tiles_total=len(plan),years=list(range(1990,2025)),note='Native categorical data; raw MapBiomas codes and human-edge classes. Raster availability is independent of CDR reference and observation coverage.'))

def process(t,m,years,reader,method):
    if completed(t,method):return
    raw=fetch_classes(t,list(years),reader)
    d=calculate(t,m,years,raw,method)
    save(ROOT/(t['id']+'.json'),d)
    print(t['id'],'landscape comparison archived',flush=True)
    try:archive_native(t,years,raw,method,d)
    except Exception as exc:print(t['id'],'native raster pending:',type(exc).__name__,flush=True)

def publish(method,plan,done):
    found=[]
    for tid,entry in sorted(done.items()):
        if completed(entry['tile'],method):found.append(tid)
    save(Path('data/cdr/landscape/index.json'),dict(method_id=method,version=VERSION,configuration=CONFIG,tiles=found,tiles_analyzed=len(found),tiles_total=len(plan),tiles_cdr_completed=len(done),complete=len(found)==len(plan),
        note='Pixel-wise CDR grouped by pinned MapBiomas classes. Forest Formation is an upland candidate only; floodable forest is mapped class 6. Transition endpoints do not establish continuous persistence or restoration. No Hess validation yet. Annual summaries are pixel-year observations, not unique disturbances.'))

def tests():
    raw=np.full((40,40),3,dtype=np.uint8);raw[20,20]=15;raw[20,25]=6;raw[5,5]=0
    a,b=classify(raw)
    assert a[20,25]==1 and a[20,20]==2 and b[20,21]==0 and b[20,25]==2
    assert transitions(np.array([3,15,3,0]),np.array([6,3,15,3])).tolist()==[0,1,2,4]
    rows=summary(np.array([[0,1,0]]),['a','b'],np.array([[True,False,True]]),np.array([[.6,.5,np.nan]]),np.array([[.2,np.nan,np.nan]]),np.array([[.75,np.nan,np.nan]]))
    assert rows[0][:3]==[2,2,1] and rows[0][-1]==1 and rows[1][:3]==[1,0,0]
    t={'h':4,'w':4};a=np.full((35,40,40),3,dtype=np.uint8);a[:,20,20]=15
    native=native_arrays(t,list(range(1990,2025)),a)
    assert native.shape==(70,4,4) and native.dtype==np.uint8 and native[0,2,2]==15 and native[35,2,2]==6
    print('Landscape classification, transition, eligible observation and native raster array tests passed.',flush=True)
if __name__=='__main__':tests()
