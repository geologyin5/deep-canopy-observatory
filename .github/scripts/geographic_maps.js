/* Geographic context and explicitly dated comparison overlays.
   No interpolation, no change to the scientific archive or primary map. */
window.DCMaps=(()=>{
'use strict';
const configs={
 rain:{label:'Rainfall · daily',base:'data/regional/maps/',field:null,lo:0,hi:30,units:'mm',colors:['#eef7f5','#52adc4','#174c86']},
 temp:{label:'Mean air temperature · daily',base:'data/temperature/',field:'mean_c',lo:20,hi:35,units:'°C',colors:['#507eae','#f8e6a4','#b63e36']},
 soil:{label:'Soil moisture · 0–7 cm',base:'data/soil_moisture/',field:'sm_0_7',lo:0,hi:.6,units:'m³/m³',colors:['#be783e','#f3edc8','#26769c']},
 soil2:{label:'Soil moisture · 7–28 cm',base:'data/soil_moisture/',field:'sm_7_28',lo:0,hi:.6,units:'m³/m³',colors:['#be783e','#f3edc8','#26769c']},
 soil3:{label:'Soil moisture · 28–100 cm',base:'data/soil_moisture/',field:'sm_28_100',lo:0,hi:.6,units:'m³/m³',colors:['#be783e','#f3edc8','#26769c']},
 modis:{label:'MODIS NDVI · latest composite',url:'data/vegetation/vegetation_latest.geojson',field:'ndvi',lo:-1,hi:1,units:'',colors:['#a75143','#f1e4ad','#1c6845']},
 evi:{label:'MODIS EVI · latest composite',url:'data/vegetation/vegetation_latest.geojson',field:'evi',lo:-1,hi:1,units:'',colors:['#a75143','#f1e4ad','#1c6845']},
 ndvi:{label:'Landsat NDVI · latest year',url:'data/landsat/landsat_latest.geojson',field:'ndvi',lo:-1,hi:1,units:'',colors:['#a75143','#f1e4ad','#1c6845']},
 nbr:{label:'Landsat NBR · latest year',url:'data/landsat/landsat_latest.geojson',field:'nbr',lo:-1,hi:1,units:'',colors:['#a75143','#f1e4ad','#1c6845']},
 cdr:{label:'CDR · evaluation-period mean R',url:'data/cdr/region/tiles.geojson',field:'mean_resistance',lo:0,hi:1,units:'',colors:['#b94841','#f2d778','#176345']},
 fires:{label:'Recent VIIRS thermal anomalies',url:'data/fires/fires_recent.geojson',points:true}
};
const cache=new Map();
function json(url){if(!cache.has(url))cache.set(url,fetch(url).then(r=>{if(!r.ok)throw Error('Archive unavailable');return r.json()}).catch(e=>{cache.delete(url);throw e}));return cache.get(url)}
const finite=v=>typeof v==='number'&&Number.isFinite(v);
function color(v,c){if(!finite(v))return '#b5bdb8';const x=Math.max(0,Math.min(1,(v-c.lo)/(c.hi-c.lo)))*2,i=Math.min(1,Math.floor(x)),f=x-i;const a=c.colors[i],b=c.colors[i+1],parts=[1,3,5].map(k=>Math.round(parseInt(a.slice(k,k+2),16)*(1-f)+parseInt(b.slice(k,k+2),16)*f));return 'rgb('+parts.join(',')+')'}
function node(tag,txt,cls){const e=document.createElement(tag);if(txt)e.textContent=txt;if(cls)e.className=cls;return e}
async function read(c){
 if(c.base){const [m,g]=await Promise.all([json(c.base+'index.json'),json('data/regional/maps/grid.geojson')]);const d=m.latest_date,y=m.years.find(y=>String(y.year)===d.slice(0,4));if(!y)throw Error('Latest year unavailable');const a=await json(c.base+y.file),idx=a.dates.indexOf(d),arr=(c.field?a.values[c.field]:a.values)[idx];if(idx<0||!Array.isArray(arr)||arr.length!==g.features.length)throw Error('Archive shape mismatch');return {geo:{type:'FeatureCollection',features:g.features.map(f=>({...f,properties:{...f.properties,value:arr[f.properties.cell_index]}}))},field:'value',date:d,detail:'0.25° ERA5 archive cells'};}
 const g=await json(c.url),p=g.features?.[0]?.properties||{};if(c.points){const days=g.features.map(f=>f.properties.acq_date).filter(Boolean).sort();return {geo:g,date:days.length?days[0]+' to '+days.at(-1):'No returned detections',detail:'Satellite detection coordinates; not confirmed fires'};}
 return {geo:g,field:c.field,date:c.field==='mean_resistance'?'2014–2024':String(p.composite_start??p.year??'Date unavailable'),detail:c.field==='mean_resistance'?'Completed reconstruction tile averages only; partial footprint':'0.25° archived spectral summaries, not native-resolution imagery'};
}
function base(map){
 const satellite=L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}',{maxZoom:19,attribution:'Imagery © Esri and contributors'});
 const streets=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'});
 L.control.layers({'Satellite imagery':satellite,'Street map':streets},null,{position:'topright',collapsed:true}).addTo(map);
 map.createPane('dcComparison');map.getPane('dcComparison').style.zIndex='420';map.getPane('dcComparison').style.pointerEvents='none';
 const section=node('div','','dc-map-compare');const parent=map.getContainer().parentNode;parent.insertBefore(section,map.getContainer().nextSibling);
 const title=node('strong','Compare environmental layers');const label=node('label','Additional layer (latest archived period)');const select=node('select');select.setAttribute('aria-label','Additional comparison layer');select.append(new Option('None — show primary layer only',''));for(const [k,c] of Object.entries(configs))select.append(new Option(c.label,k));label.append(select);
 const opacityLabel=node('label','Comparison opacity');const opacity=node('input');opacity.type='range';opacity.min=0;opacity.max=100;opacity.value=55;opacity.setAttribute('aria-label','Comparison layer opacity');opacityLabel.append(opacity);
 const controls=node('div','','dc-compare-controls');controls.append(label,opacityLabel);const status=node('p','Primary layer uses the page’s selected date; comparisons use their own latest available period. Satellite imagery is contextual, not date-matched.','dc-compare-note');status.setAttribute('role','status');const legend=node('div','','dc-compare-legend');section.append(title,controls,status,legend);
 let overlay=null,seq=0;
 function applyOpacity(){if(!overlay)return;const n=+opacity.value/100;overlay.eachLayer(l=>{if(l.setStyle){const c=configs[select.value];const f=l.feature;l.setStyle({fillOpacity:c?.points||finite(f?.properties?.[l.options.dcField])?n:0,opacity:c?.points?n:0})}})}
 select.addEventListener('change',async()=>{const token=++seq;if(overlay){overlay.remove();overlay=null}legend.replaceChildren();const c=configs[select.value];if(!c){status.textContent='No comparison overlay. Satellite imagery is geographic context, not the observation date.';return}status.textContent='Loading archived comparison…';try{const d=await read(c);if(token!==seq)return;const n=+opacity.value/100;
 overlay=L.geoJSON(d.geo,{pane:'dcComparison',interactive:false,style:f=>({dcField:d.field,stroke:false,fillColor:color(f.properties[d.field],c),fillOpacity:finite(f.properties[d.field])?n:0}),pointToLayer:(f,ll)=>L.circleMarker(ll,{pane:'dcComparison',radius:4,color:'#fff',weight:1,opacity:n,fillColor:'#ff8239',fillOpacity:n,interactive:false})}).addTo(map);
 status.textContent=c.label+' · '+d.date+' · '+d.detail+'. Compare visually; periods and spatial supports differ. No interpolation or causal inference.';
 if(c.points){legend.textContent='Orange points: returned thermal detections';}else{const bar=node('div','','dc-compare-bar');bar.style.background='linear-gradient(to right,'+c.colors.join(',')+')';const scale=node('div','','dc-compare-scale');scale.append(node('span',c.lo+' '+c.units),node('span',c.hi+' '+c.units));legend.append(bar,scale,node('small','Values outside the display range use endpoint colors. Missing values are transparent.'))}
 }catch(e){if(token===seq)status.textContent='Comparison unavailable: '+e.message}});opacity.addEventListener('input',applyOpacity);
 map.on('unload',()=>section.remove());return satellite;
}
return {base};
})();