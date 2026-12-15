"""Preserve completed regional CDR summary GeoTIFFs in a versioned GitHub release.
Does not call Earth Engine or modify CDR checkpoints. Run only on trusted main.
"""
import hashlib
import io
import json
import os
import re
import zipfile
from pathlib import Path

import requests
import rasterio
from rasterio.io import MemoryFile
from affine import Affine

BANDS = ('C0','nH','nE','water','eligible','RH','RE','deltaR','C_2024','D_2024','R_2024')
NAME = re.compile(r'(r\d{2}_c\d{2})_summary\.tif\Z')
LABEL = re.compile(r'cdr artifact (\d+) count (\d+)\Z')


def sha(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def validate(name, data, checkpoint):
    match = NAME.fullmatch(name)
    if not match or match[1] not in checkpoint['tiles']:
        raise ValueError(f'Unexpected or uncommitted raster: {name}')
    t = checkpoint['tiles'][match[1]]['tile']
    with MemoryFile(data) as mem, mem.open() as ds:
        if (ds.driver != 'GTiff' or ds.crs != rasterio.crs.CRS.from_epsg(32620)
            or (ds.width, ds.height) != (t['w'], t['h'])
            or not ds.transform.almost_equals(Affine(30,0,t['x'],0,-30,t['y']), precision=1e-6)
            or ds.descriptions != BANDS or ds.nodata != -9999
            or ds.tags().get('method_id') != checkpoint['method_id']):
            raise ValueError(f'Raster metadata does not match checkpoint: {name}')
    return match[1]


def unpack(data, checkpoint):
    out = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = [f for f in z.infolist() if not f.is_dir()]
        if not 1 <= len(files) <= 4:
            raise ValueError('Expected one to four regional summary TIFFs')
        for f in files:
            # Never extract archive paths to disk or execute downloaded contents.
            name = Path(f.filename).name
            if not NAME.fullmatch(name) or f.file_size > 20_000_000 or name in out:
                raise ValueError('Unexpected archive member or duplicate raster')
            payload = z.read(f)
            validate(name, payload, checkpoint)
            out[name] = payload
    return out


class GitHub:
    def __init__(self):
        self.repo = os.environ['GITHUB_REPOSITORY']
        self.base = 'https://api.github.com/repos/' + self.repo
        self.s = requests.Session()
        self.s.headers.update({'Authorization': 'Bearer '+os.environ['GH_TOKEN'],
                               'Accept':'application/vnd.github+json',
                               'X-GitHub-Api-Version':'2022-11-28'})

    def request(self, method, url, **kwargs):
        if url.startswith('/'):
            url = self.base + url
        r = self.s.request(method,url,timeout=(15,120),**kwargs)
        if not r.ok:
            # Avoid logging signed artifact redirect URLs or token-bearing headers.
            raise RuntimeError(f'GitHub {method} request failed: HTTP {r.status_code}')
        return r

    def pages(self, path, key=None, **params):
        for page in range(1, 1001):
            obj = self.request('GET',path,params={**params,'per_page':100,'page':page}).json()
            rows = obj[key] if key else obj
            yield from rows
            if len(rows) < 100:
                return
        raise RuntimeError('Pagination limit exceeded')

    def release(self, tag):
        r = self.s.get(self.base+'/releases/tags/'+tag,timeout=(15,60))
        if r.status_code == 200:
            return r.json()
        if r.status_code != 404:
            raise RuntimeError(f'Release lookup failed: HTTP {r.status_code}')
        return self.request('POST','/releases',json={
            'tag_name':tag,'target_commitish':'main',
            'name':'CDR regional summary rasters — '+tag.removeprefix('cdr-rasters-'),
            'body':('Rolling archive of 30 m regional summary GeoTIFFs from completed CDR reconstruction tiles. '
                    'Experimental reconstruction, not a validated reproduction of the original research. '
                    'Partial spatial coverage until all 624 tiles are archived. EPSG:32620; NoData=-9999. '
                    'Bands: '+', '.join(BANDS)+'. Individual assets are not overwritten. '
                    'Annual spectral stacks are not included. See data/cdr/region/summary.json for methodology.'),
            'draft':False,'prerelease':True,'make_latest':'false'}).json()

    def assets(self, release):
        return {a['name']:a for a in self.pages(f"/releases/{release['id']}/assets") if a['state']=='uploaded'}

    def upload(self, release, name, data, label):
        url = release['upload_url'].split('{',1)[0]
        if not url.startswith('https://uploads.github.com/'):
            raise RuntimeError('Unexpected upload host')
        a = self.request('POST',url,params={'name':name,'label':label},data=data,
                         headers={'Content-Type':'image/tiff'}).json()
        if a['state']!='uploaded' or a['size']!=len(data) or a.get('digest')!=sha(data):
            raise RuntimeError(f'Upload verification failed for {name}; inspect release before retry')
        return a


def complete_artifacts(assets):
    groups = {}
    for name,a in assets.items():
        m = LABEL.fullmatch(a.get('label') or '')
        if NAME.fullmatch(name) and m and a.get('digest'):
            groups.setdefault((int(m[1]),int(m[2])),set()).add(name)
    return {artifact for (artifact,count),names in groups.items() if len(names)==count}


def main():
    cp = json.loads(Path('data/cdr/region/checkpoint.json').read_text())
    method = cp['method_id']
    if not re.fullmatch(r'[0-9a-f]{16}',method):
        raise ValueError('Unexpected method ID')
    if not cp['tiles']:
        print('No completed regional tiles yet'); return
    gh = GitHub()
    release = gh.release('cdr-rasters-'+method)
    if release.get('immutable'):
        raise RuntimeError('Release is immutable; rolling asset uploads are not possible')
    assets = gh.assets(release)
    done = complete_artifacts(assets)
    # List only artifacts generated by successful CDR workflow runs on main.
    runs = {r['id'] for r in gh.pages('/actions/workflows/cdr-monitoring.yml/runs','workflow_runs',branch='main',status='success')
            if r.get('head_repository',{}).get('full_name')==gh.repo}
    artifacts = sorted((a for a in gh.pages('/actions/artifacts','artifacts')
        if not a['expired'] and a.get('workflow_run',{}).get('id') in runs
        and a['name']==f"cdr-regional-rasters-{a['workflow_run']['id']}"),key=lambda a:a['id'])
    for a in artifacts:
        if a['id'] in done:
            continue
        if a['size_in_bytes']>100_000_000:
            raise ValueError('Unexpectedly large artifact')
        blob = gh.request('GET',f"/actions/artifacts/{a['id']}/zip").content
        if a.get('digest') and a['digest']!=sha(blob):
            raise ValueError('Artifact digest mismatch')
        rasters = unpack(blob,cp)
        for name,data in rasters.items():
            if name in assets:
                old = assets[name]
                if old.get('digest')!=sha(data):
                    raise ValueError(f'Existing release asset differs from artifact: {name}; not overwritten')
                print(f'Already archived: {name}',flush=True)
                continue
            assets[name] = gh.upload(release,name,data,f"cdr artifact {a['id']} count {len(rasters)}")
            print(f'Archived {name}',flush=True)
    expected = {f'{tile}_summary.tif' for tile in cp['tiles']}
    stored = expected & assets.keys()
    missing = sorted(expected-stored)
    print(f'Archived {len(stored)}/{len(expected)} completed regional tiles; {624-len(stored)} of 624 total still to archive.')
    print(release['html_url'])
    if missing:
        raise RuntimeError('Completed tiles missing from release: '+', '.join(missing)+'. Check expired/missing artifacts before continuing.')


if __name__=='__main__':
    main()
