"""Generate rolling monthly scientific bulletins from published data, without API calls."""
import calendar, csv, datetime as dt, json, math, sys
from collections import defaultdict
from pathlib import Path
from statistics import mean

N=80

def read(p):
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None

def write(p,v):
    p.write_text(json.dumps(v,allow_nan=False,indent=2),encoding='utf-8')

def finite(x): return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def vector(v): return isinstance(v,list) and len(v)==N and all(finite(x) for x in v)
def days(month):
    y,m=map(int,month.split('-'));return calendar.monthrange(y,m)[1]
def complete_month(month,byday):
    return all(f'{month}-{d:02d}' in byday for d in range(1,days(month)+1))
def row(section,variable,value,unit,coverage,source,note=''):
    return dict(section=section,variable=variable,value=value,unit=unit,coverage=coverage,source=source,note=note)

CLIMATE=[('regional/maps',None,'Rainfall total','mm','sum'),('temperature','mean_c','Mean air temperature','°C','mean'),('temperature','min_c','Mean daily minimum air temperature','°C','mean'),('temperature','max_c','Mean daily maximum air temperature','°C','mean'),('soil_moisture','sm_0_7','Soil moisture 0–7 cm','m³/m³','mean'),('soil_moisture','sm_7_28','Soil moisture 7–28 cm','m³/m³','mean'),('soil_moisture','sm_28_100','Soil moisture 28–100 cm','m³/m³','mean')]

def collect_climate(root,cutoff):
    out=defaultdict(list); cache={}
    for folder,key,label,unit,op in CLIMATE:
        if folder not in cache:
            idx=read(root/folder/'index.json') or {}; cache[folder]=[(a,read(root/folder/a['file'])) for a in idx.get('years',[])]
        monthly=defaultdict(dict)
        for a,obj in cache[folder]:
            if obj is None: continue
            vals=obj['values'] if key is None else obj['values'][key]
            if len(vals)!=len(obj['dates']): raise ValueError('Date/value mismatch: '+folder)
            for date,v in zip(obj['dates'],vals):
                d=dt.date.fromisoformat(date); m=date[:7]
                if d.year!=int(a['year']): raise ValueError('Archive year mismatch')
                if m>=cutoff: continue
                if date in monthly[m]: raise ValueError('Duplicate date: '+folder+' '+date)
                monthly[m][date]=mean(v) if vector(v) and (key is not None or min(v)>=0) else None
        for m,byday in monthly.items():
            valid={d:v for d,v in byday.items() if finite(v)}; ok=complete_month(m,valid)
            v=(sum(valid.values()) if op=='sum' else mean(valid.values())) if ok else None
            out[m].append(row('Climate',label,v,unit,f'{len(valid)}/{days(m)} complete 80-cell days','ECMWF ERA5 via Open-Meteo','Equal-cell grid average; '+('sum of daily spatial means.' if op=='sum' else 'mean of daily spatial means.')+' Not a forest-only or area-weighted estimate.'))
    return out

def collect_drought(root,cutoff,out):
    idx=read(root/'drought/index.json') or {}
    for a in idx.get('years',[]):
        obj=read(root/'drought'/a['file']) or {}
        for m,rec in obj.items():
            if m>=cutoff: continue
            for scale in ('3','12'):
                v=rec.get(scale,{}).get('spi'); valid=[x for x in v if finite(x)] if isinstance(v,list) and len(v)==N else []
                ready=idx.get('spi_ready',{}).get(scale) is True
                out[m].append(row('Drought','SPI-'+scale+' cells at or below −1',sum(x<=-1 for x in valid) if ready and len(valid)==N else None,'cells',f'{len(valid)}/80 valid cells; baseline '+('ready' if ready else 'not ready'),'ERA5 precipitation; observatory SPI','Count of grid cells, not forest area. Baseline 1991–2020.'))

def collect_hydrology(root,cutoff,out):
    idx=read(root/'hydrology/stations.json') or {}
    for station in idx.get('stations',[]):
        monthly=defaultdict(dict)
        for y in station.get('years',[]):
            for a in read(root/'hydrology'/station['code']/f'daily_{y}.json') or []:
                date,value,consistency,flag=a; m=date[:7]
                if m>=cutoff: continue
                if date in monthly[m]: raise ValueError('Duplicate gauge date')
                monthly[m][date]=value if str(consistency)=='2' and str(flag) in ('1','2') and finite(value) else None
        for m,byday in monthly.items():
            valid={d:v for d,v in byday.items() if finite(v)}
            out[m].append(row('Hydrology',station['name']+' ('+station['code']+') mean stage',mean(valid.values()) if complete_month(m,valid) else None,'m',f'{len(valid)}/{days(m)} reviewed daily values','ANA HidroWeb / ServiceANA','Station-specific gauge datum; not river depth or a shared elevation. Provisional telemetry excluded.'))

def collect_modis(root,cutoff,out):
    idx=read(root/'vegetation/index.json') or {}
    for a in idx.get('years',[]):
        obj=read(root/'vegetation'/a['file'])
        if obj is None: continue
        if len(obj['dates'])!=len(obj['values']): raise ValueError('MODIS date/value mismatch')
        for date,values in zip(obj['dates'],obj['values']):
            m=date[:7]
            if m>=cutoff: continue
            if len(values)!=N: raise ValueError('MODIS grid mismatch')
            valid=[v for v in values if len(v)>=3 and all(finite(x) for x in v[:3]) and .2<=v[2]<=1 and -1<=v[0]<=1 and -1<=v[1]<=1]
            for i,label in [(0,'NDVI'),(1,'EVI')]:
                out[m].append(row('Vegetation',f'MODIS {label} composite starting {date}',mean(v[i] for v in valid) if valid else None,'index',f'{len(valid)}/80 cells ≥20% valid coverage','MODIS/061/MOD13Q1','Equal mean of qualifying cell composites. Composite start date is not a monthly observation; no forest-only mask.'))

def collect_fire(root,cutoff,out):
    idx=read(root/'fires/history/index.json') or {}; sensor='VIIRS_NOAA20_SP'
    for a in idx.get('months',[]):
        m=a['month']
        if m>=cutoff: continue
        c=a.get('coverage',{}).get(sensor); n=a.get('counts',{}).get(sensor)
        obj=read(root/'fires/history'/f'{m}.geojson') or {}
        features=[f for f in obj.get('features',[]) if f.get('properties',{}).get('source')==sensor]
        ok=(isinstance(c,list) and len(c)==2 and c[0]<=m+'-01' and c[1]>=f'{m}-{days(m):02d}' and isinstance(n,int) and n>=0 and len(features)==n and 'features' in obj and all(f['properties'].get('acq_date','').startswith(m+'-') for f in features))
        out[m].append(row('Thermal anomalies','NOAA-20 VIIRS thermal detections',n if ok else None,'detections','Full-month archive and row count verified' if ok else 'Archive coverage or counts incomplete','NASA FIRMS VIIRS NOAA-20 standard processing','Detection count, not unique fires or burned area. Archive coverage does not guarantee clear-sky detection.'))

def archive_status(root):
    result=[]
    for folder,label in [('regional/maps','Rainfall'),('temperature','Temperature'),('soil_moisture','Soil moisture'),('vegetation','MODIS vegetation'),('landsat','Landsat spectral')]:
        a=read(root/folder/'index.json') or {}
        result.append({'dataset':label,'latest':a.get('latest_date'),'records':a.get('archived_count',sum(x.get('days',0) for x in a.get('years',[]))),'unit':'composites' if folder=='vegetation' else 'annual composites' if folder=='landsat' else 'archived days','source':a.get('source',a.get('dataset'))})
    c=read(root/'cdr/region/summary.json') or {}; mon=read(root/'cdr/monitoring/index.json') or {}; periods=[]
    for a in mon.get('periods',[]):
        s=read(root/'cdr/monitoring'/a['period']/'summary.json') or {}
        if not s or s.get('method_id')!=mon.get('method_id'): continue
        periods.append({k:s.get(k) for k in ('period','start','end_exclusive','tiles_done','tiles_total','observed_pixels','observed_fraction','mean_R','mean_D','mean_C','complete')})
    return {'archives':result,'historical_cdr':{k:c.get(k) for k in ('tiles_done','tiles_total','eligible_pixels','eligible_km2','mean_resistance','complete','method_id')},'contemporary_cdr':periods,'monitor_method_id':mon.get('method_id'),'spi':(read(root/'drought/index.json') or {}).get('spi_ready',{})}

def build(root,out,today=None):
    today=today or dt.datetime.now(dt.timezone.utc).date(); cutoff=today.strftime('%Y-%m'); latest=(today.replace(day=1)-dt.timedelta(days=1)).strftime('%Y-%m')
    out.mkdir(parents=True,exist_ok=True); monthly=collect_climate(root,cutoff)
    for fn in (collect_drought,collect_hydrology,collect_modis,collect_fire): fn(root,cutoff,monthly)
    monthly.setdefault(latest,[])
    # Keep the archive honest: every selected month has all climate headings even when missing entirely.
    reports=[]; now=dt.datetime.now(dt.timezone.utc).isoformat()
    for m,rows in sorted(monthly.items(),reverse=True):
        seen={r['variable'] for r in rows if r['section']=='Climate'}
        for folder,key,label,unit,op in CLIMATE:
            if label not in seen: rows.append(row('Climate',label,None,unit,f'0/{days(m)} complete 80-cell days','ECMWF ERA5 via Open-Meteo','No complete daily values archived.'))
        for label,unit,source,section in [('SPI-3 cells at or below −1','cells','ERA5 precipitation','Drought'),('SPI-12 cells at or below −1','cells','ERA5 precipitation','Drought'),('NOAA-20 VIIRS thermal detections','detections','NASA FIRMS','Thermal anomalies')]:
            if not any(r['variable']==label for r in rows):rows.append(row(section,label,None,unit,'No qualifying monthly archive',source))
        for section,label,source in [('Hydrology','Reviewed station observations','ANA HidroWeb'),('Vegetation','MODIS composites starting in month','MODIS/061/MOD13Q1')]:
            if not any(r['section']==section for r in rows):rows.append(row(section,label,None,'','No qualifying records archived',source))
        rows.sort(key=lambda r: (['Climate','Drought','Hydrology','Vegetation','Thermal anomalies'].index(r['section']),r['variable']))
        data={'month':m,'generated_utc':now,'status':'Rolling retrospective bulletin; revised as archives grow. Not a fixed research release.','rows':rows}
        write(out/(m+'.json'),data)
        with (out/(m+'.csv')).open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=['month','generated_utc','section','variable','value','unit','coverage','source','note']);w.writeheader();w.writerows({'month':m,'generated_utc':now,**r} for r in rows)
        reports.append({'month':m,'available_values':sum(r['value'] is not None for r in rows),'total_rows':len(rows)})
    write(out/'index.json',{'generated_utc':now,'latest_closed_month':latest,'reports':reports,**archive_status(root)})
    print(f'Generated {len(reports)} monthly bulletins through {latest} (rolling revisions).')

if __name__=='__main__':
    root=Path(sys.argv[1] if len(sys.argv)>1 else 'public/data'); build(root,root/'reports')
