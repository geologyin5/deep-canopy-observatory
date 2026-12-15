"""Archive ANA river-stage observations, preserving provider quality and time labels."""
import calendar, csv, json, math, time, gzip
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import xml.etree.ElementTree as ET
from openpyxl import Workbook

ROOT=Path('data/hydrology')
BASE='https://telemetriaws1.ana.gov.br/ServiceANA.asmx/'
# Barcelos (14480000) retired from future collection; existing archives are preserved.
STATIONS=[('14990000','Manaus','Rio Negro'),('14900050','Novo Airão','Rio Negro'),('14100000','Manacapuru','Rio Solimões'),('14910000','Paricatuba','Rio Negro'),('14941000','Rio Cuieiras','Rio Cuieiras'),('14840000','Moura','Rio Negro'),('14050000','Anamã','Rio Solimões')]
FIELDS=['station_code','date','time_provider','stage_cm','stage_m','consistency','daily_mean','quality_flag','measurement_type','inserted_provider']
TFIELDS=['station_code','timestamp_provider','stage_cm','stage_m']
TODAY=datetime.now(ZoneInfo('America/Manaus')).date()

def save(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False),encoding='utf-8')
def load(p,default):
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else default

def local(t): return t.rsplit('}',1)[-1]
def number(v):
    if v is None or not v.strip(): return None
    n=float(v.replace(',','.'))
    if not math.isfinite(n): raise ValueError('Nonfinite level')
    return n

def fetch(code,method,a,b,**kw):
    params=dict(codEstacao=code,dataInicio=a.strftime('%d/%m/%Y'),dataFim=b.strftime('%d/%m/%Y'),**kw)
    with urlopen(Request(BASE+method+'?'+urlencode(params),headers={'User-Agent':'DeepCanopyObservatory/1.0'}),timeout=90) as response:
        raw=response.read(30_000_001)
    if len(raw)>30_000_000: raise ValueError('Response too large')
    tree=ET.fromstring(raw)
    if any(local(e.tag).lower() in ('fault','error','html','exception') for e in tree.iter()): raise ValueError('Provider error response')
    return raw,tree

def fields(tree):
    for e in tree.iter():
        r={local(c.tag):(c.text or '').strip() for c in e if not len(c)}
        if 'DataHora' in r: yield r

def parse_history(tree,code,a,b,level):
    out=[]
    for r in fields(tree):
        if not any(k.startswith('Cota') for k in r): continue
        if r.get('EstacaoCodigo')!=code: raise ValueError('Station mismatch')
        if r.get('NivelConsistencia')!=str(level): raise ValueError('Consistency mismatch')
        dt=datetime.fromisoformat(r['DataHora']); y,m=dt.year,dt.month
        for d in range(1,calendar.monthrange(y,m)[1]+1):
            day=date(y,m,d)
            if not a<=day<=b: continue
            k=f'Cota{d:02d}'; v=number(r.get(k)); flag=r.get(k+'Status','')
            if v is None: continue
            out.append(dict(zip(FIELDS,[code,day.isoformat(),dt.strftime('%H:%M:%S'),v,v/100,str(level),r.get('MediaDiaria',''),flag,r.get('TipoMedicaoCotas',''),r.get('DataIns','')])))
    return out

def parse_telemetry(tree,code,a,b):
    out=[]
    for r in fields(tree):
        if 'Nivel' not in r: continue
        if r.get('CodEstacao')!=code: raise ValueError('Telemetry station mismatch')
        dt=datetime.fromisoformat(r['DataHora']); v=number(r['Nivel'])
        if v is None or not a<=dt.date()<=b: continue
        out.append(dict(zip(TFIELDS,[code,dt.isoformat(sep=' '),v,v/100])))
    return out

def read_csv(p,cols):
    if not p.exists(): return []
    with p.open(newline='',encoding='utf-8') as f:
        rd=csv.DictReader(f)
        if rd.fieldnames!=cols: raise ValueError('Unexpected archive schema')
        rows=list(rd)
    for r in rows:
        for k in ('stage_cm','stage_m'): r[k]=float(r[k])
    return rows

def write_table(p,cols,rows,description):
    with p.with_suffix('.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(rows)
    wb=Workbook(write_only=True);ws=wb.create_sheet('Observations');ws.append(cols)
    for r in rows: ws.append([r[k] for k in cols])
    meta=wb.create_sheet('Metadata')
    for r in [('Source','ANA HidroWeb / legacy ServiceANA'),('Product',description),('Stage','Centimetres as reported; metres = cm / 100'),('Datum','Station-specific gauge datum; not river depth or common elevation'),('Time','Provider timestamp retained; timezone not independently verified'),('Quality','Historical consistency and daily status flags retained; telemetry provisional'),('Station locations','Gauge coordinates not independently verified')]: meta.append(r)
    wb.save(p.with_suffix('.xlsx'))

def history_key(r): return tuple(str(r[k]) for k in ('date','time_provider','consistency','daily_mean','measurement_type','inserted_provider','quality_flag','stage_cm'))
def telemetry_key(r): return r['timestamp_provider']
def select_daily(rows):
    # Chart only actual provider daily-mean series with acceptable flags; no interpolation.
    daily={}
    for r in rows:
        if r['daily_mean']!='1' or r['quality_flag'] not in ('1','2'): continue
        key=(int(r['consistency']),r['inserted_provider'],r['time_provider'])
        old=daily.get(r['date'])
        if old is None or key>old[0]: daily[r['date']]=(key,r)
    return [daily[d][1] for d in sorted(daily)]

def run():
    ROOT.mkdir(parents=True,exist_ok=True); summary=[]; now=datetime.now(timezone.utc).isoformat(); any_success=False
    for code,name,river in STATIONS:
        folder=ROOT/code; folder.mkdir(exist_ok=True); rawdir=folder/'raw';rawdir.mkdir(exist_ok=True)
        progress=load(folder/'progress.json',{}); checks={}; errors=[]
        h=read_csv(folder/'water_levels.csv',FIELDS); tele=read_csv(folder/'telemetry.csv',TFIELDS)
        hm={history_key(r):r for r in h};tm={telemetry_key(r):r for r in tele}
        # Refresh current and preceding calendar year; one older 10-year window per station/run.
        ranges=[(date(TODAY.year-1,1,1),TODAY,'recent')]
        last=TODAY.year-2
        for end in range(last,1899,-10):
            start=max(1900,end-9); tag=f'{start}-{end}'
            if any(f'{tag}:{level}' not in progress for level in (1,2)):
                ranges.append((date(start,1,1),date(end,12,31),tag));break
        for a,b,tag in ranges:
            for level in (2,1):
                task=f'{tag}:{level}'
                if tag!='recent' and task in progress: continue
                try:
                    raw,tree=fetch(code,'HidroSerieHistorica',a,b,tipoDados='1',nivelConsistencia=str(level))
                    rows=parse_history(tree,code,a,b,level)
                    with gzip.open(rawdir/f'history_{tag}_{level}.xml.gz','wb') as f:f.write(raw)
                    for r in rows: hm[history_key(r)]=r
                    result={'rows':len(rows),'checked_utc':now,'start':str(a),'end':str(b),'status':'records returned' if rows else 'no records returned; availability unverified'}
                    checks[task]=result;progress[task]=result;any_success=True
                except Exception as exc: errors.append(f'{task}: {exc}')
                time.sleep(.5)
        try:
            a=TODAY-timedelta(days=7);raw,tree=fetch(code,'DadosHidrometeorologicos',a,TODAY)
            rows=parse_telemetry(tree,code,a,TODAY)
            with gzip.open(rawdir/'telemetry_recent.xml.gz','wb') as f:f.write(raw)
            for r in rows:tm[telemetry_key(r)]=r
            checks['telemetry']={'rows':len(rows),'checked_utc':now,'status':'records returned' if rows else 'no records returned; availability unverified'};any_success=True
        except Exception as exc: errors.append(f'telemetry: {exc}')
        h=sorted(hm.values(),key=history_key);tele=sorted(tm.values(),key=telemetry_key)
        if h:write_table(folder/'water_levels',FIELDS,h,'Historical daily values; may include multiple series and revisions')
        if tele:write_table(folder/'telemetry',TFIELDS,tele,'Provisional timestamped telemetry')
        daily=select_daily(h); years={}
        for r in daily:years.setdefault(r['date'][:4],[]).append([r['date'],r['stage_m'],r['consistency'],r['quality_flag']])
        for y,rows in years.items():save(folder/f'daily_{y}.json',rows)
        save(folder/'telemetry_recent.json',[[r['timestamp_provider'],r['stage_m']] for r in tele[-3000:]])
        save(folder/'progress.json',progress)
        s={'code':code,'name':name,'river':river,'historical_rows':len(h),'daily_count':len(daily),'years':sorted(years),'first_daily':daily[0]['date'] if daily else None,'last_daily':daily[-1]['date'] if daily else None,'latest_telemetry':tele[-1] if tele else None,'telemetry_rows':len(tele),'checked_utc':now,'checks':checks,'errors':errors,'history_windows_checked':len([k for k in progress if not k.startswith('recent')])}
        summary.append(s);print(name, len(h),'historical rows;',len(tele),'telemetry;',errors,flush=True)
    if not any_success: raise RuntimeError('All data access requests failed; no publication')
    save(ROOT/'stations.json',{'source':'ANA HidroWeb / ServiceANA','checked_utc':now,'stations':summary})
    with (ROOT/'all_stations_latest.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f);w.writerow(['station_code','name','river','timestamp_provider','stage_m']);
        for s in summary:
            if s['latest_telemetry']:w.writerow([s['code'],s['name'],s['river'],s['latest_telemetry']['timestamp_provider'],s['latest_telemetry']['stage_m']])
if __name__=='__main__':run()
