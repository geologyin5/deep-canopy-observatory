"use strict";
(async()=>{
 const root=document.getElementById("real-lab");if(!root)return;
 const base="data/cases/recovered-example-01/";
 try{
 const response=await fetch(base+"summary.json",{cache:"no-cache"});if(!response.ok)throw Error("No published case");
 const d=await response.json();if(d.schema!==1||!Array.isArray(d.frames)||!d.frames.length)throw Error("Invalid case schema");
 const $=id=>document.getElementById(id);
 $("real-status").textContent=d.title+" · "+d.version+" · "+d.id;
 $("real-controls").hidden=false;$("real-panels").hidden=false;
 $("real-frame").max=d.frames.length-1;
 $("real-credit").textContent=d.credit+" — "+d.notes;
 $("real-stats").textContent="Stack response: "+d.stack_score.toFixed(2)+" · Native support: "+d.support+" · Withheld reference corroboration: "+(d.future_reference_corroborated?"yes":"no");
 const layerNames={raw:"Exposure-normalized FITS preview",background:"Search-window median background",signed:"Signed matched-filter response (−6 to +6)",mask:"Search-window valid response mask",residual:"Native leave-one-out median residual",future:"Fixed-prefix prospective response"};
 let generation=0,timer=null;
 function marker(ctx,x,y,color,kind){ctx.strokeStyle=color;ctx.lineWidth=2;ctx.beginPath();if(kind==="square"){ctx.rect(x-9,y-9,18,18)}else{ctx.arc(x,y,8,0,Math.PI*2)}ctx.stroke()}
 async function draw(canvas,url,frame,overlay,token){
   const img=new Image();img.src=base+url;await img.decode();if(token!==generation)return;
   canvas.width=d.width;canvas.height=d.height;const ctx=canvas.getContext("2d");ctx.drawImage(img,0,0,d.width,d.height);
   if(!overlay)return;
   for(const [kind,color,shape] of [["model","#ffb269","square"],["measured","#63f7bc","circle"],["reference","#b5a1ff","square"]]){
     if(kind==="reference"&&!$("real-reference").checked)continue;
     for(const p of d[kind]||[])if(p.frame===frame)marker(ctx,p.x,p.y,color,shape)
   }
   for(const p of d.forecast||[])if(p.frame===frame){
     if(p.predicted)marker(ctx,...p.predicted,"#ffb269","square");
     if(p.measured&&p.hit)marker(ctx,...p.measured,"#63f7bc","circle");
   }
 }
 async function render(){
   const token=++generation,i=+$("real-frame").value,f=d.frames[i],select=$("real-layer"),old=select.value;
   select.replaceChildren(...Object.keys(f.layers).map(k=>new Option(layerNames[k]||k,k)));
   select.value=Object.hasOwn(f.layers,old)?old:(f.withheld?"future":"raw");
   $("real-number").textContent=(i+1)+" / "+d.frames.length+" · "+f.utc+" · "+(f.withheld?"Withheld exposure":"Detection prefix");
   $("real-layer-title").textContent=layerNames[select.value];
   try{await Promise.all([draw($("real-raw"),f.layers.raw,i,false,token),draw($("real-processed"),f.layers[select.value],i,$("real-overlay").checked,token)]);}
   catch(e){if(token===generation)$("real-number").textContent+=" · image load failed";}
 }
 for(const id of ["real-frame","real-layer","real-overlay","real-reference"])$(id).addEventListener("input",render);
 $("real-play").addEventListener("click",()=>{if(timer){clearInterval(timer);timer=null;$("real-play").textContent="Play"}else{timer=setInterval(()=>{$("real-frame").value=(+$("real-frame").value+1)%d.frames.length;render()},850);$("real-play").textContent="Pause"}});
 await render();
 }catch(e){document.getElementById("real-status").textContent="Real observation assets are not published yet. The synthetic teaching demonstration remains available below."}
})();
