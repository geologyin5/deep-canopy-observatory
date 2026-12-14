"""Generate compact web map data from the regional ERA5 rainfall CSV archive."""
import csv
import json
import math
from datetime import date, timedelta
from pathlib import Path

ROOT = Path('data/regional')
OUT = ROOT / 'maps'
CENTERS = [(y / 4, x / 4) for y in range(-15, -7)
           for x in range(-247, -237)]
INDEX = {center: i for i, center in enumerate(CENTERS)}
SOURCE = 'ECMWF ERA5 via Open-Meteo'


def save(path, data):
    payload = json.dumps(data, separators=(',', ':'), allow_nan=False)
    if not path.exists() or path.read_text(encoding='utf-8') != payload:
        temp = path.with_suffix(path.suffix + '.tmp')
        temp.write_text(payload, encoding='utf-8')
        temp.replace(path)


def geometry(lat, lon):
    h = 0.125
    return {'type': 'Polygon', 'coordinates': [[
        [lon-h, lat-h], [lon+h, lat-h], [lon+h, lat+h],
        [lon-h, lat+h], [lon-h, lat-h]]]}


def make():
    files = sorted(ROOT.glob('rainfall_????.csv'))
    if not files:
        raise FileNotFoundError('No annual rainfall CSV found')
    OUT.mkdir(parents=True, exist_ok=True)
    features, site_ids, years = [], None, []
    latest_day, latest_values = None, None
    for path in files:
        year = int(path.stem.split('_')[-1])
        daily = {}
        ids = [None] * len(CENTERS)
        with path.open(newline='', encoding='utf-8') as f:
            for row in csv.DictReader(f):
                day = date.fromisoformat(row['date'])
                if day.year != year:
                    raise ValueError(f'Wrong year in {path}: {day}')
                center = (float(row['latitude']), float(row['longitude']))
                i = INDEX[center]
                if any(abs(float(row[k])-c) > .02 for k,c in zip(('grid_latitude','grid_longitude'),center)):
                    raise ValueError(f'Provider grid mismatch: {center}')
                sid = row['site_id']
                if ids[i] not in (None, sid):
                    raise ValueError(f'Inconsistent site ID: {center}')
                ids[i] = sid
                values = daily.setdefault(day.isoformat(), [None]*len(CENTERS))
                if values[i] is not None:
                    raise ValueError(f'Duplicate observation: {day} {sid}')
                mm = float(row['precipitation_mm'])
                if not math.isfinite(mm) or mm < 0:
                    raise ValueError(f'Invalid rainfall: {day} {sid}')
                values[i] = mm
        if not daily or any(None in v for v in daily.values()):
            raise ValueError(f'Incomplete daily grid in {path}')
        if len(set(ids)) != len(CENTERS):
            raise ValueError('Nonunique site identifiers')
        if site_ids is None:
            site_ids = ids
        elif ids != site_ids:
            raise ValueError('Site IDs differ between years')
        days = sorted(daily)
        for a,b in zip(days, days[1:]):
            if date.fromisoformat(b)-date.fromisoformat(a) != timedelta(days=1):
                raise ValueError(f'Missing dates in {path}: {a} to {b}')
        save(OUT / f'daily_{year}.json', {'year':year, 'units':'mm',
             'dates':days, 'values':[daily[d] for d in days]})
        years.append({'year':year, 'file':f'daily_{year}.json',
                      'first_date':days[0], 'last_date':days[-1], 'days':len(days)})
        latest_day, latest_values = days[-1], daily[days[-1]]
        print(f'{year}: {len(days)} days, {len(days)*len(CENTERS)} observations')
    for i, (lat,lon) in enumerate(CENTERS):
        features.append({'type':'Feature','id':i, 'geometry':geometry(lat,lon),
                         'properties':{'cell_index':i,'site_id':site_ids[i],
                                       'latitude':lat,'longitude':lon}})
    save(OUT/'grid.geojson', {'type':'FeatureCollection','features':features})
    latest = [{**f,'properties':{**f['properties'], 'date':latest_day,
                'precipitation_mm':latest_values[i], 'source':SOURCE}}
              for i,f in enumerate(features)]
    save(ROOT/'rainfall_latest.geojson', {'type':'FeatureCollection','features':latest})
    save(OUT/'index.json', {'source':SOURCE,'units':'mm','timezone':'America/Manaus',
                           'grid':'grid.geojson','cell_count':len(CENTERS),
                           'grid_spacing_degrees':0.25, 'latest_date':latest_day,
                           'years':years})
    print(f'Generated {len(features)} polygons; latest date: {latest_day}')


if __name__ == '__main__':
    make()
