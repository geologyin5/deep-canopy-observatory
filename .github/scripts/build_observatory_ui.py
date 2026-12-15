"""Apply the shared Deep Canopy Observatory UI to static pages at publication time.
Run after the existing site files have been copied to public/. Source pages and
scientific scripts are never modified. Only old header navigation is replaced.
"""
from pathlib import Path
from html import escape
import re, sys

GROUPS = [
    ('Climate & water', [
        ('rainfall.html','Rainfall','Daily precipitation, accumulation and geographic grids.','ERA5 · Daily','01'),
        ('temperature.html','Temperature','Daily air temperature and thermal trends.','ERA5 · Daily','02'),
        ('drought.html','Drought & anomalies','Precipitation anomalies and standardized precipitation indices.','ERA5 · Monthly','03'),
        ('soil-moisture.html','Soil moisture','Volumetric soil water at three depths.','ERA5 · Daily','04'),
        ('hydrology.html','River stage','Historical and recent gauge observations.','ANA HidroWeb','05'),
        ('fires.html','Thermal anomalies','Satellite-detected active heat signatures, not confirmed fires.','VIIRS','06'),
    ]),
    ('Earth observation', [
        ('vegetation.html','MODIS vegetation','Quality-screened NDVI and EVI composites.','MODIS · 250 m source','07'),
        ('landsat.html','Landsat spectral','Annual NDVI and NBR cell summaries.','Landsat · 30 m source','08'),
        ('canopy-productivity.html','Canopy structure & productivity','Leaf area, absorbed radiation and gross primary productivity.','MODIS · 500 m source','08B'),
        ('radar.html','Radar observation','Orbit-specific Sentinel-1 VV and VH backscatter and incidence angle.','Sentinel-1 · 100 m samples','08C'),
    ]),
    ('CDR research', [
        ('cdr.html','CDR framework & methodology','Scientific foundations, original research methods and results.','Original research','09'),
        ('cdr-explorer.html','Historical CDR explorer','Live experimental reconstruction, tile coverage, annual resistance and data downloads.','1990–2024','09B'),
        ('cdr-spatial.html','CDR spatial explorer','Geographic coverage, native 30 m raster comparison and pixel-level CDR calculations.','Geographic maps','09C'),
        ('cdr-atlas.html','Condition–resistance atlas','Bivariate canopy condition and resistance classification, native pixel maps and class statistics.','Annual & quarterly · paired pixels','09D'),
        ('cdr-temporal.html','CDR temporal dynamics','Reference strategies, interval deficits, persistence and temporal variability.','Historical & monitoring','09E'),
        ('cdr-spatial-sensitivity.html','CDR spatial sensitivity','Geographic comparison of reference, weighting and eligibility choices.','Tile diagnostics','09F'),
        ('cdr-events.html','Disturbance event assessment','Documented events, phase contrasts and independent exposure evidence.','Event research','09G'),
        ('cdr-hydrology.html','Hydrological state explorer','Seasonal river-stage distributions, soil moisture and reference-aware CDR relationships.','Hydrological research','09H'),
        ('cdr-landscape.html','Ecological landscape comparison','Historical and annual land cover, human-edge distances and forest transitions.','Native-grid strata','09I'),
        ('sensitivity.html','Sensitivity analysis','Explore how methodological choices affect resistance and eligibility.','15 scenarios','10'),
        ('monitoring.html','Contemporary CDR','Quarterly and annual monitoring using the frozen historical reference.','2025 onward','11'),
    ]),
    ('Analysis', [
        ('analysis.html','Statistical analysis','Time-aligned correlation, regression and lagged responses.','Interactive tools','12'),
        ('trends.html','Trend analysis','Mann–Kendall trends and Sen’s slope estimates.','Interactive tools','13'),
        ('cdr-environment.html','CDR–environment relationships','Explore resistance alongside climate and other environmental factors.','Research tools','14'),
        ('regression.html','Multivariable regression','Fit joint CDR–environment associations with model diagnostics and chronological holdout.','Research tools','15'),
        ('spatial.html','Spatial autocorrelation','Explore geographic patterns in canopy condition, disturbance and resistance.','Research tools','16'),
        ('reports.html','Scientific reports','Monthly environmental monitoring bulletins and archive status.','Automated reports','17'),
        ('methods.html','Scientific documentation','Research methodology, data provenance, reproducibility and citations.','Documentation','18'),
        ('downloads.html','Data catalogue','Download environmental archives, GIS layers and CDR raster products.','Data access','19'),
        ('support.html','Support open science','Support independent research and meet our contributors.','Sponsorship','20'),
    ]),
]
MARK = '''<svg class="dc-mark" viewBox="0 0 48 48" aria-hidden="true"><rect x="1" y="1" width="46" height="46" rx="12" fill="#d4e8a9"/><path d="M12 32C10 18 22 11 36 12c0 15-7 24-18 23M13 35 31 17M20 28v-9M25 23h8" fill="none" stroke="#17483a" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>'''
CSS = '''
:root{--dc-bg:#f0f3ef;--dc-ink:#172d29;--dc-muted:#5a6c65;--dc-green:#175747;--dc-line:#dbe4de;--dc-dark:#102f29;--dc-lime:#d4e8a9;--dc-width:1280px;--ink:var(--dc-ink);--muted:var(--dc-muted);--line:var(--dc-line);--green:var(--dc-green);color-scheme:light}
*{box-sizing:border-box}body{margin:0;background:var(--dc-bg);color:var(--dc-ink);font:15px/1.65 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}body [hidden]{display:none!important}a:focus-visible,button:focus-visible,summary:focus-visible,select:focus-visible,input:focus-visible{outline:3px solid #b18032;outline-offset:3px}.dc-skip{position:absolute;top:-100px;left:16px;padding:10px 18px;background:#fff;color:#143c31;z-index:10000}.dc-skip:focus{top:10px}.dc-nav{background:var(--dc-dark);color:#fff;position:sticky;top:0;z-index:2000;box-shadow:0 2px 14px #102f291f}.dc-nav-inner{max-width:var(--dc-width);margin:auto;padding:13px 24px;display:flex;align-items:center;gap:24px;justify-content:space-between}.dc-brand{display:flex;align-items:center;gap:10px;color:#fff!important;text-decoration:none;min-width:max-content}.dc-mark{width:40px;height:40px;flex:none;display:block}.dc-brand strong{display:block;font-size:16px;line-height:1.15;letter-spacing:-.025em}.dc-brand span span{display:block;font-size:10px;text-transform:uppercase;letter-spacing:.19em;color:#a9c4b6;margin-top:4px}.dc-menu{display:flex;align-items:center;gap:5px;flex-wrap:wrap;margin:0}.dc-menu a,.dc-menu summary{font:600 12.5px/1.4 system-ui,sans-serif;color:#e6f0e9;text-decoration:none;padding:10px 11px;border-radius:7px;cursor:pointer;white-space:nowrap;margin:0}.dc-menu summary{list-style:none;display:flex;gap:7px;align-items:center}.dc-menu summary::-webkit-details-marker{display:none}.dc-menu summary:after{content:'⌄';font-size:14px;color:#b7d3c0}.dc-menu details{position:relative}.dc-menu details[open] summary,.dc-menu a:hover,.dc-menu summary:hover,.dc-menu .dc-group-active>summary,.dc-menu a[aria-current=page]{background:#ffffff16;color:#e5f6be}.dc-dropdown{position:absolute;right:0;top:calc(100% + 7px);min-width:246px;background:#fff;border:1px solid var(--dc-line);border-radius:12px;padding:7px;box-shadow:0 12px 40px #0e302b24;z-index:2001}.dc-dropdown a{display:block;color:var(--dc-ink);white-space:normal;padding:11px 13px}.dc-dropdown a:hover,.dc-dropdown a[aria-current=page]{background:#edf3e9;color:#175747}.dc-studio{font-size:12px!important;border:1px solid #ffffff32}.dc-page-hero{position:relative;overflow:hidden;background:linear-gradient(112deg,#153c33,#225b48);color:#fff;padding:32px max(24px,calc((100vw - var(--dc-width))/2 + 24px)) 39px;border-bottom:1px solid #17493b;isolation:isolate}.dc-page-hero::after,.dc-home-hero::after{content:'';position:absolute;z-index:-1;inset:0 0 0 52%;background:repeating-radial-gradient(ellipse at 95% 10%,transparent 0 22px,#d4e8a914 23px 24px,transparent 25px 40px);pointer-events:none}.dc-breadcrumb{display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:12px;color:#d3e4d8;margin-bottom:20px}.dc-breadcrumb a{color:#e2efcf!important;text-decoration:none;margin:0!important}.dc-page-hero small{font-weight:650;color:#b9d3bf;letter-spacing:.16em;font-size:11px}.dc-page-hero h1{font:600 clamp(29px,4.1vw,48px)/1.13 system-ui,sans-serif;letter-spacing:-.045em;margin:10px 0 12px;max-width:1000px}.dc-page-hero p{font-size:15px;line-height:1.6;color:#d7e9df;max-width:850px;margin:5px 0}.dc-page-hero p+p{font-size:13px;color:#b8d4c2}.dc-shell-main{max-width:var(--dc-width);padding:28px 24px 56px;margin:auto;min-width:0}.dc-shell-main .panel{border:1px solid var(--dc-line);border-radius:14px;box-shadow:0 2px 10px #122f2910;padding:clamp(16px,2.1vw,26px);margin-bottom:18px;min-width:0}.dc-shell-main h2{font:650 clamp(18px,2vw,22px)/1.35 system-ui,sans-serif;letter-spacing:-.025em;margin:0 0 14px;color:#173a31}.dc-shell-main h3{color:#25493e}.dc-shell-main .layout{gap:18px}.dc-shell-main .metrics{gap:12px}.dc-shell-main .metric{border:1px solid var(--dc-line);border-radius:10px;background:#f8faf7;padding:15px;min-width:0;overflow-wrap:anywhere}.dc-shell-main .big{color:#175747;font-variant-numeric:tabular-nums;letter-spacing:-.035em}.dc-shell-main .muted,.dc-shell-main .sub,.dc-shell-main .status{color:var(--dc-muted)}.dc-shell-main .note{border-left:3px solid #b48b48;padding:10px 14px;background:#faf8f1;border-radius:0 6px 6px 0}.dc-shell-main select,.dc-shell-main input:not([type=range]):not([type=checkbox]):not([type=radio]){border:1px solid #b9c9c1;border-radius:8px;min-height:40px;padding:8px 10px;background:#fff;max-width:100%}.dc-shell-main button:not(.leaflet-control-zoom-in):not(.leaflet-control-zoom-out){border-radius:8px}.dc-shell-main .links a{border-radius:8px;background:#f8faf7;border-color:var(--dc-line);padding:9px 12px}.dc-shell-main .links a:hover{background:#e6efe2}.dc-shell-main th{background:#edf3ee}.dc-shell-main td,.dc-shell-main th{border-color:var(--dc-line)}.dc-shell-main .mapcard{border-radius:10px}.dc-shell-main a{color:#185747}.dc-shell-main a.cta,.dc-shell-main a.cta:visited{display:inline-flex;align-items:center;justify-content:center;min-height:44px;background:var(--dc-green);color:#fff;text-decoration:none;border-radius:8px;padding:10px 16px;font-weight:650;line-height:1.4}.dc-shell-main a.cta:hover,.dc-shell-main a.cta:focus-visible{background:#102f29;color:#fff;text-decoration:none}.dc-shell-main a.cta:active{background:#0b2721;color:#fff}.dc-footer{background:#e6ece5;border-top:1px solid var(--dc-line);color:#435e53}.dc-footer-inner{max-width:var(--dc-width);padding:30px 24px;margin:auto;display:flex;align-items:flex-start;justify-content:space-between;gap:18px;flex-wrap:wrap}.dc-footer strong{color:#173a31;font-size:14px}.dc-footer p{font-size:12px;max-width:550px;margin:5px 0}.dc-footer a{color:#175747;font-size:12px;margin-right:14px}.dc-home-hero{position:relative;isolation:isolate;overflow:hidden;background:linear-gradient(120deg,#102f29 12%,#1b4c3c 72%,#255d46);color:white;padding:60px max(24px,calc((100vw - var(--dc-width))/2 + 24px)) 56px}.dc-hero-grid{display:grid;grid-template-columns:1.15fr .85fr;align-items:center;gap:44px}.dc-kicker{font-size:11px;text-transform:uppercase;font-weight:700;letter-spacing:.18em;color:#cfe3aa}.dc-home-hero h1{font:600 clamp(38px,5.2vw,70px)/1.05 system-ui,sans-serif;letter-spacing:-.055em;margin:18px 0 20px}.dc-home-hero h1 span{color:#d4e8a9}.dc-home-hero p{color:#d4e4da;font-size:16px;max-width:620px;margin:0 0 26px}.dc-cta{display:flex;gap:10px;flex-wrap:wrap}.dc-cta a{display:inline-block;text-decoration:none;border:1px solid #d4e8a94f;padding:12px 17px;border-radius:8px;color:#fff;font-size:13px;font-weight:700}.dc-cta a:first-child{background:#d4e8a9;color:#16372c;border-color:#d4e8a9}.dc-hero-card{background:#ffffff09;border:1px solid #c9dfca32;border-radius:17px;padding:22px;backdrop-filter:blur(4px)}.dc-hero-card h2{font-size:15px;color:#fff;margin:8px 0 3px}.dc-hero-card p{font-size:12px;margin:0 0 14px;color:#c4dbcb}.dc-grid-illustration{display:grid;grid-template-columns:repeat(10,1fr);gap:4px;margin:16px 0}.dc-grid-illustration span{aspect-ratio:1;border:1px solid #c9dfca30;border-radius:3px;background:#a5c58e35}.dc-grid-illustration span:nth-child(7n+1),.dc-grid-illustration span:nth-child(9n+4){background:#d4e8a95c}.dc-grid-illustration span:nth-child(13n+1){background:#78a5a26b}.dc-hero-card .dc-grid-caption{font-size:11px;margin:0}.dc-overview{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:0 0 38px}.dc-stat{background:#fff;border:1px solid var(--dc-line);border-radius:12px;padding:16px 18px}.dc-stat span{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--dc-muted);font-weight:650;display:block}.dc-stat strong{font-size:clamp(19px,2.3vw,28px);color:#175747;letter-spacing:-.045em;display:block;line-height:1.4;margin:5px 0;overflow-wrap:anywhere}.dc-stat small{font-size:11px;color:var(--dc-muted);display:block}.dc-section-head{display:flex;justify-content:space-between;align-items:end;gap:18px;margin:34px 0 15px}.dc-section-head h2{margin:0;font-size:25px}.dc-section-head p{margin:0;color:var(--dc-muted);font-size:13px}.dc-section-index{color:#698071;font:600 11px system-ui,sans-serif;letter-spacing:.1em;text-transform:uppercase;margin-bottom:5px}.dc-tools{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:13px}.dc-tool{display:flex;flex-direction:column;min-width:0;min-height:166px;padding:19px 20px;background:#fff;border:1px solid var(--dc-line);border-radius:13px;text-decoration:none;box-shadow:0 2px 7px #18362d06;transition:border-color .15s,transform .15s}.dc-tool:hover{border-color:#86a894;transform:translateY(-2px)}.dc-tool-top{display:flex;align-items:center;justify-content:space-between;gap:8px}.dc-tool-number{font-size:11px;font-weight:700;letter-spacing:.1em;color:#779183}.dc-tool-tag{font-size:11px;font-weight:600;color:#476b5a;background:#edf3e9;padding:4px 8px;border-radius:5px;white-space:normal}.dc-tool h3{font-size:18px;margin:13px 0 5px;line-height:1.3;letter-spacing:-.025em;color:#173a31}.dc-tool p{font-size:13px;color:#526860;margin:0 0 14px;line-height:1.5}.dc-tool-bottom{margin-top:auto;display:flex;justify-content:space-between;color:#175747;font-size:12px;font-weight:650}.dc-research-note{display:grid;grid-template-columns:1fr auto;align-items:center;gap:24px;padding:24px;border:1px solid var(--dc-line);border-radius:13px;background:#e7eee3;margin-top:35px}.dc-research-note h2{margin:0 0 7px}.dc-research-note p{font-size:13px;margin:0;color:#4f655b}.dc-research-note a{font-weight:650;white-space:nowrap}.dc-progress{height:5px;background:#e5ede6;border-radius:8px;overflow:hidden;margin-top:8px}.dc-progress span{display:block;width:0;height:100%;background:#458465;border-radius:8px}
@media(max-width:1050px){.dc-nav-inner{align-items:flex-start;flex-wrap:wrap;gap:7px 18px}.dc-menu{width:100%}.dc-dropdown{right:auto;left:0}.dc-hero-grid{gap:24px}.dc-nav{position:relative}}@media(max-width:760px){.dc-nav-inner{padding:12px 16px}.dc-menu{gap:2px;display:flex;flex-wrap:wrap}.dc-menu a,.dc-menu summary{padding:8px 9px;font-size:12px}.dc-menu details{position:static}.dc-dropdown{position:static;min-width:0;box-shadow:none;margin:3px 0 6px;width:100%;max-width:100%}.dc-menu details[open]{flex-basis:100%}.dc-dropdown a{color:var(--dc-ink)}.dc-brand strong{font-size:15px}.dc-page-hero{padding:24px 16px 28px}.dc-shell-main{padding:20px 14px 40px}.dc-home-hero{padding:35px 18px}.dc-hero-grid{grid-template-columns:1fr}.dc-hero-card{max-width:430px}.dc-overview{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px;margin-bottom:24px}.dc-stat{padding:13px}.dc-tools{grid-template-columns:repeat(2,minmax(0,1fr));gap:9px}.dc-tool{padding:15px;min-height:170px}.dc-tool h3{font-size:16px}.dc-section-head{display:block;margin-top:26px}.dc-section-head p{margin-top:4px}.dc-research-note{grid-template-columns:1fr}.dc-footer-inner{padding:24px 16px}}@media(max-width:400px){.dc-tools{grid-template-columns:1fr}.dc-hero-card{padding:16px}.dc-menu .dc-studio{display:none}.dc-shell-main .metrics{grid-template-columns:1fr}}@media(prefers-reduced-motion:reduce){.dc-tool{transition:none}.dc-tool:hover{transform:none}}
'''

def nav(current):
    h = ['<a class="dc-skip" href="#dc-main">Skip to content</a><div class="dc-nav"><div class="dc-nav-inner">',f'<a class="dc-brand" href="index.html">{MARK}<span><strong>Deep Canopy</strong><span>Observatory</span></span></a>','<nav class="dc-menu" aria-label="Main navigation">']
    h.append('<a href="index.html"'+(' aria-current="page"' if current=='index.html' else '')+'>Overview</a>')
    for group,pages in GROUPS:
        active=any(p[0]==current for p in pages)
        h.append(f'<details{" class=dc-group-active" if active else ""}><summary>{escape(group)}</summary><div class="dc-dropdown">')
        for file,title,*_ in pages:
            h.append(f'<a href="{file}"'+(' aria-current="page"' if current==file else '')+f'>{escape(title)}</a>')
        h.append('</div></details>')
    h.append('<a href="about.html"'+(' aria-current="page"' if current=='about.html' else '')+'>About</a>')
    h.append('<a href="support.html"'+(' aria-current="page"' if current=='support.html' else '')+'>Support</a>')
    h.append('<a class="dc-studio" href="https://deepcanopystudio.com/">Studio ↗</a></nav></div></div>')
    return ''.join(h)

FOOTER = '''<footer class="dc-footer"><div class="dc-footer-inner"><div><strong>Deep Canopy Observatory</strong><p>Independent environmental research and open-data exploration in the central Brazilian Amazon. Sarah L Delgado · Deep Canopy Studio.</p><p>Archives may be incomplete; consult the methodology and coverage on each explorer before interpreting results.</p></div><div><a href="index.html">Overview</a><a href="about.html">About the researcher</a><a href="cdr.html">Research methods</a><a href="https://github.com/geologyin5/deep-canopy-observatory">Source &amp; data ↗</a><a href="https://deepcanopystudio.com/">Deep Canopy Studio ↗</a></div></div></footer>'''
NAV_JS = '''<script data-dc-ui>document.querySelectorAll('.dc-menu details').forEach(d=>d.addEventListener('toggle',()=>{if(d.open)document.querySelectorAll('.dc-menu details').forEach(o=>{if(o!==d)o.open=false})}));document.addEventListener('click',e=>{if(!e.target.closest('.dc-menu'))document.querySelectorAll('.dc-menu details[open]').forEach(d=>d.open=false)});document.addEventListener('keydown',e=>{if(e.key==='Escape'){const d=document.querySelector('.dc-menu details[open]');if(d){d.open=false;d.querySelector('summary').focus()}}});</script>'''

def transform(source, target):
    # All current pages use a single simple header. Refuse surprising layouts.
    headers=list(re.finditer(r'<header\b[^>]*>(.*?)</header>',source,re.S|re.I))
    if len(headers)!=1 or len(re.findall(r'<main\b[^>]*>',source,re.I))!=1:
        raise ValueError(f'{target}: unexpected header/main structure')
    header=headers[0].group(1)
    if re.search(r'\bid\s*=',header):
        raise ValueError(f'{target}: header contains functional IDs; inspect before redesign')
    group='About' if target=='about.html' else next(g for g,pp in GROUPS if any(p[0]==target for p in pp))
    # Only remove the known old navigation, not descriptions or research attribution.
    header=re.sub(r'<nav\b[^>]*>.*?</nav>','',header,flags=re.S|re.I)
    header=re.sub(r'<p\b[^>]*>\s*<a\b[^>]*>.*?</a>\s*</p>','',header,flags=re.S|re.I)
    header=re.sub(r'<a\b[^>]*>.*?</a>','',header,flags=re.S|re.I)
    crumb=f'<div class="dc-breadcrumb"><a href="index.html">Overview</a><span aria-hidden="true">/</span><span>{escape(group)}</span></div>'
    new_header=nav(target)+'<header class="dc-page-hero">'+crumb+header.strip()+'</header>'
    out=source[:headers[0].start()]+new_header+source[headers[0].end():]
    out=re.sub(r'</head>', '<link rel="stylesheet" href="observatory.css">\n</head>',out,count=1,flags=re.I)
    out=re.sub(r'<main>', '<main id="dc-main" class="dc-shell-main">',out,count=1,flags=re.I)
    if 'id="dc-main"' not in out: raise ValueError(f'{target}: main cannot be styled safely')
    out=re.sub(r'</main>',lambda _: '</main>'+FOOTER,out,count=1,flags=re.I)
    out=re.sub(r'</body>',lambda _: NAV_JS+'</body>',out,count=1,flags=re.I)
    return out

HOME_JS = '''<script>
(async()=>{const get=async p=>{const r=await fetch(p,{cache:'no-cache'});if(!r.ok)throw Error('Not published');return r.json()};const set=(id,v)=>document.getElementById(id).textContent=v;try{const r=await get('data/regional/maps/index.json');if(r.latest_date)set('dc-rain-date',r.latest_date);if(Number.isFinite(r.cell_count))set('dc-cells',r.cell_count)}catch(e){set('dc-rain-date','Unavailable')}try{const r=await get('data/cdr/region/summary.json');if(Number.isFinite(r.tiles_done)&&Number.isFinite(r.tiles_total)&&r.tiles_total>0){set('dc-cdr-count',r.tiles_done+' / '+r.tiles_total);document.getElementById('dc-progress-fill').style.width=Math.max(0,Math.min(100,r.tiles_done/r.tiles_total*100))+'%';set('dc-cdr-status',r.complete?'Regional reconstruction complete':'Partial reconstruction · not a full-region estimate')}}catch(e){set('dc-cdr-count','Unavailable')}try{const r=await get('data/cdr/monitoring/index.json');if(Array.isArray(r.periods)){set('dc-periods',r.periods.length);set('dc-period-note',r.periods.filter(p=>p.complete).length+' fully processed periods')}}catch(e){set('dc-periods','Unavailable')}})();
</script>'''

def homepage():
    descs=['Daily and historical environmental conditions.','Satellite-derived canopy and spectral condition.','Original framework and ongoing reconstruction.','Explore patterns, trends and associations.']
    h=['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="Open environmental data and experimental ecological resistance research across the central Brazilian Amazon."><title>Deep Canopy Observatory | Central Amazon</title><link rel="stylesheet" href="observatory.css"></head><body>',nav('index.html'),'''<header class="dc-home-hero"><div class="dc-hero-grid"><div><div class="dc-kicker">Independent Earth observation · Central Brazilian Amazon</div><h1>A closer look at a <span>changing forest.</span></h1><p>Explore environmental conditions, satellite observations and ecological resistance across the central Amazon. An open research observatory combining historical archives with continuing monitoring.</p><div class="dc-cta"><a href="rainfall.html">Explore environmental data →</a><a href="cdr.html">Discover the CDR framework</a></div></div><div class="dc-hero-card"><div class="dc-kicker">Monitoring network</div><h2>Central Amazon study area</h2><p>Shared 0.25° environmental grid · 10 × 8 cells</p><div class="dc-grid-illustration" aria-hidden="true">''','<span></span>'*80,'''</div><p class="dc-grid-caption">Schematic grid illustration, not a map or measured data.</p></div></div></header><main class="dc-shell-main" id="dc-main"><section aria-label="Archive overview" class="dc-overview"><div class="dc-stat"><span>Monitoring grid cells</span><strong id="dc-cells">80</strong><small>0.25° climate and spectral grid</small></div><div class="dc-stat"><span>Latest rainfall record</span><strong id="dc-rain-date">Loading…</strong><small>Archived observation date</small></div><div class="dc-stat"><span>Historical CDR tiles</span><strong id="dc-cdr-count">Loading…</strong><small id="dc-cdr-status">30 m experimental reconstruction</small><div class="dc-progress" aria-hidden="true"><span id="dc-progress-fill"></span></div></div><div class="dc-stat"><span>Contemporary periods</span><strong id="dc-periods">Loading…</strong><small id="dc-period-note">Annual and quarterly archives</small></div></section>''']
    for i,(group,pages) in enumerate(GROUPS,1):
        h.append(f'<section aria-labelledby="dc-section-{i}"><div class="dc-section-head"><div><div class="dc-section-index">Collection {i:02d}</div><h2 id="dc-section-{i}">{escape(group)}</h2></div><p>{escape(descs[i-1])}</p></div><div class="dc-tools">')
        for file,title,desc,tag,num in pages:
            h.append(f'<a class="dc-tool" href="{file}"><div class="dc-tool-top"><span class="dc-tool-number">{num}</span><span class="dc-tool-tag">{escape(tag)}</span></div><h3>{escape(title)}</h3><p>{escape(desc)}</p><div class="dc-tool-bottom"><span>Open explorer</span><span aria-hidden="true">→</span></div></a>')
        h.append('</div></section>')
    h.append('''<section class="dc-research-note"><div><h2>Science with context</h2><p>Data availability, quality masks and spatial coverage are documented in each explorer. Original research results and experimental automated reconstructions are kept distinct. Associations are not evidence of causation.</p></div><div><a href="cdr.html">Read the research methods →</a><br><a href="about.html">Meet the researcher →</a></div></section></main>''')
    return ''.join(h)+FOOTER+HOME_JS+NAV_JS+'</body></html>\n'


def geographic_upgrade(source, target):
    """Use actual geography by default; preserve the existing fast-grid fallback."""
    climate={'rainfall.html','temperature.html','soil-moisture.html'}
    spectral={'vegetation.html','landsat.html'}
    if target not in climate | spectral | {'drought.html','fires.html'}:
        return source
    pattern=r"L\.tileLayer\('https://tile\.openstreetmap\.org/\{z\}/\{x\}/\{y\}\.png',\{[^}]*\}\)"
    mapvar='leafletMap' if target in climate else 'leaf' if target in spectral else 'geoMap' if target=='drought.html' else 'map'
    source,n=re.subn(pattern, 'DCMaps.base('+mapvar+')',source,count=1)
    if n!=1:
        raise ValueError(target+': expected geographic basemap not found')
    if target in climate:
        old='move(dates.length-1)}catch(e)'
        new='move(dates.length-1);toggleGeographic()}catch(e)'
        source=source.replace("Rainfall remains from the local archive.","The selected observations remain from the local archive.").replace("Rainfall data remain available","Archived data remain available")
        if target=='temperature.html':
            source=source.replace('Interactive geographic rainfall map','Interactive geographic temperature map')
    elif target in spectral:
        old='setDate(dates.length-1)}catch(e)'
        new='setDate(dates.length-1);toggleMap()}catch(e)'
        source=source.replace('fillOpacity:.72','fillOpacity:.62')
    elif target=='drought.html':
        old="refreshLeaflet()};render()}catch(e)"
        new="refreshLeaflet()};render();toggleMap()}catch(e)"
    else:
        old='await selectPeriod()}catch(e)'
        new='await selectPeriod();toggleMap()}catch(e)'
    if source.count(old)!=1:
        raise ValueError(target+': expected map initialization not found')
    source=source.replace(old,new,1)
    source=source.replace('geographic basemap','geographic map')
    source=source.replace('</head>','<script src="geographic_maps.js"></script></head>',1)
    return source


# Reference-duration results are explicitly separate from the original products.
REFERENCE_PAGES={'cdr-landscape.html','cdr-hydrology.html','cdr-events.html','cdr-spatial-sensitivity.html','cdr-temporal.html','cdr.html','cdr-explorer.html','cdr-spatial.html','cdr-atlas.html','sensitivity.html','monitoring.html','analysis.html','trends.html','cdr-environment.html','regression.html','spatial.html','reports.html','methods.html','downloads.html'}
REFERENCE_PANEL='''<section id="dc-reference-study" class="dc-reference-study"><h2>Reference-period sensitivity</h2><p>Compare the 5-, 10-, 15- and 24-year reference windows on the same historical observations. The original 1990–2013 products remain available. On reference-enabled tools, the analytical selector switches to the separately computed matched-support products; this panel provides the comparison diagnostics. Unavailable products are not substituted with fixed-reference results.</p><p class="dc-ref-status" role="status">Loading reference-duration archive…</p><div class="dc-ref-output"></div><p><a href="sensitivity.html">Full sensitivity analysis</a> · <a href="cdr.html">CDR methodology</a></p></section><script src="reference_study.js" defer></script>'''
def reference_panel(source,target):
    if target not in REFERENCE_PAGES: return source
    # Provide a visible entry point without moving or changing primary charts.
    jump='<div class="dc-reference-jump" style="padding:12px 16px;margin:12px 0;border:1px solid #dbe4de;border-radius:8px;background:#fff"><strong>Reference-period sensitivity</strong> · <a href="#dc-reference-study">Compare reference windows ↓</a><br><small>Use the reference selector on supported analytical tools to switch calculated results. The comparison below documents sensitivity; the original archive remains unchanged.</small></div>'
    return source.replace('<main>','<main>'+jump,1).replace('</main>',REFERENCE_PANEL+'</main>',1)

def build(public):
    public=Path(public)
    # The original index is still the rainfall source in the repository. The
    # overview is generated only in the deployment directory.
    all_pages=[p[0] for _,pages in GROUPS for p in pages]+['about.html']
    source={p:(public/('index.html' if p=='rainfall.html' else p)).read_text(encoding='utf-8') for p in all_pages}
    rendered={p:transform(reference_panel(geographic_upgrade(source[p],p),p),p) for p in all_pages}
    rendered['index.html']=homepage()
    for p,html in rendered.items():
        html = html.replace("Deep Canopy", "DeepCanopy")
        html = html.replace("DEEP CANOPY", "DEEPCANOPY")
        html = html.replace("https://geologyin5.github.io/deep-canopy-observatory/", "https://observatory.deepcanopystudio.com/")
        canonical = "https://observatory.deepcanopystudio.com/" + ("" if p == "index.html" else p)
        # Preserve relative navigation and GitHub release/source links.
        if not re.search(r'<link\b[^>]*\brel=["\']canonical["\']', html, re.I):
            html = re.sub(r'</head>', lambda _: f'<link rel="canonical" href="{escape(canonical, quote=True)}">\n</head>', html, count=1, flags=re.I)
        (public/p).write_text(html,encoding='utf-8')
    (public/'observatory.css').write_text(CSS+'''\n.dc-map-compare{padding:13px 15px;border:1px solid var(--dc-line);border-radius:9px;background:#f8faf7;margin:12px 0}.dc-compare-controls{display:flex;gap:12px 20px;align-items:end;flex-wrap:wrap;margin:8px 0}.dc-compare-controls label{display:grid;gap:4px;font-size:12px;font-weight:600;max-width:100%}.dc-compare-controls select{max-width:100%;width:100%}.dc-compare-note,.dc-compare-legend{font-size:12px;color:var(--dc-muted);margin:6px 0}.dc-compare-bar{height:10px;border-radius:4px;max-width:300px}.dc-compare-scale{display:flex;justify-content:space-between;max-width:300px}.dc-map-compare:has(select:focus-visible){outline:1px solid #87a997}.leaflet-control-layers label{display:block!important;font-size:12px!important;font-weight:400!important}.leaflet-control-layers input{min-height:0!important}\n''',encoding='utf-8')
    (public/'cdr_reference_data.js').write_text(Path(__file__).with_name('cdr_reference_data.js').read_text(encoding='utf-8'),encoding='utf-8')
    (public/'reference_study.js').write_text(Path(__file__).with_name('reference_study.js').read_text(encoding='utf-8'),encoding='utf-8')
    with (public/'observatory.css').open('a',encoding='utf-8') as f:
        f.write('''\n.dc-reference-study{background:white;border:1px solid var(--dc-line);border-radius:12px;padding:20px;margin:20px 0}.dc-reference-study h2{margin-top:0}.dc-ref-status{font-size:13px;color:var(--dc-muted)}.dc-ref-scroll{overflow-x:auto}.dc-ref-scroll table{width:100%;border-collapse:collapse;font-size:12px;min-width:640px}.dc-ref-scroll th,.dc-ref-scroll td{text-align:right;padding:8px;border-bottom:1px solid var(--dc-line);font-variant-numeric:tabular-nums}.dc-ref-scroll th:first-child,.dc-ref-scroll td:first-child{text-align:left}.dc-ref-controls{display:flex;gap:12px;flex-wrap:wrap;margin:12px 0}.dc-ref-controls label{display:grid;gap:4px;font-size:13px}.dc-ref-output svg{width:100%;height:auto;max-width:900px;display:block;margin:12px 0}.dc-ref-keys{display:flex;gap:12px;flex-wrap:wrap;font-size:12px}.dc-ref-keys span{padding-left:7px}\n''')
    (public/'geographic_maps.js').write_text(Path(__file__).with_name('geographic_maps.js').read_text(encoding='utf-8'),encoding='utf-8')
    print(f'Built shared navigation, homepage and {len(all_pages)} explorer pages.')

if __name__=='__main__':
    build(sys.argv[1] if len(sys.argv)>1 else 'public')
