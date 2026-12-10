'use strict';
const $ = id => document.getElementById(id);
const stateNames = {open:'سالك',slow:'تأخير',closed:'مغلق'};
const levels = {clear:'خفيف',busy:'متوسط',heavy:'شديد'};
const fmt = (n,d=0) => n.toLocaleString('ar-PS',{maximumFractionDigits:d});
const mins = sec => fmt(Math.ceil(sec/60))+' د';
const time = date => new Date(date).toLocaleString('ar-PS',{timeZone:'Asia/Hebron',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'});
const node = (tag,text,cls) => {const e=document.createElement(tag);if(text!=null)e.textContent=text;if(cls)e.className=cls;return e;};
const map=L.map('map',{scrollWheelZoom:false}).setView([31.535,35.098],15);
const tiles=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}).addTo(map);
tiles.on('tileerror',()=>{$('tilemsg').textContent='تعذّر تحميل بعض مربعات الخلفية. مسارات شبكة الخليل محفوظة محليًا.';});
const overlays=L.layerGroup().addTo(map);
let view, picking=false, sending=false, editId;
async function request(url,data){
  const res=await fetch(url,data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)}:{cache:'no-store'});
  if(!res.ok){const body=await res.json().catch(()=>({}));throw Error(body.error||'تعذّر الاتصال بخادم التوجيه.');}
  return res.json();
}
function fit(){
  if(!view)return;
  const pts=[view.ambulance,view.hospital,...view.reports.map(r=>r.point),...(view.recommended?.coordinates||[]),...(view.baseline?.coordinates||[])];
  map.fitBounds(L.latLngBounds(pts),{padding:[45,45],maxZoom:16});
}
function marker(p,symbol,cls,title,click){
  const m=L.marker(p,{title,icon:L.divIcon({className:'marker '+cls,html:symbol,iconSize:[31,31],iconAnchor:[15,15]}),zIndexOffset:click?0:500}).addTo(overlays);
  m.bindTooltip(title,{permanent:true,direction:cls==='hospital'?'bottom':cls==='vehicle'?'top':'right',className:'road-label',offset:[2,0]});
  if(click)m.on('click',click);
}
function draw(){
  overlays.clearLayers();
  const base=view.baseline?.coordinates, best=view.recommended?.coordinates;
  if(base?.length>1)L.polyline(base,{color:'#77508b',weight:10,dashArray:'5 10',opacity:.9}).addTo(overlays).bindTooltip('المسار الأساسي قبل احتساب البلاغات');
  if(best?.length>1){
    L.polyline(best,{color:'white',weight:7,interactive:false}).addTo(overlays);
    L.polyline(best,{color:'#007c50',weight:5}).addTo(overlays).bindTooltip('المسار المقترح للإسعاف');
  }
  for(const r of view.reports)marker(r.point,{open:'✓',closed:'×',slow:'!'}[r.state],'check-'+r.state,r.name+' · '+stateNames[r.state],()=>edit(r));
  marker(view.hospital,'H','hospital',view.hospitals[view.destination]);
  marker(view.ambulance,'✚','vehicle','إسعاف AMB-07');
}
function optionList(select,options,value){
  select.replaceChildren(...Object.entries(options).map(([k,v])=>new Option(v,k)));
  select.value=value;
}
function edit(r){
  editId=r.id;$('dialogtitle').textContent=r.name;
  for(const id of ['state','traffic','forecast'])optionList($(id),id==='state'?stateNames:levels,r[id]);
  $('edit').showModal();
}
function render(data){
  if(view && data.revision<view.revision)return;
  view=data;
  optionList($('dest'),view.hospitals,view.destination);
  $('position').textContent=view.ambulance.map(x=>x.toFixed(5)).join(' , ');
  const best=view.recommended, base=view.baseline;
  $('eta').textContent=best?mins(best.seconds):'لا يوجد مسار سالك';
  $('distance').textContent=best?'زمن الوصول المتوقع · '+fmt(best.meters/1000,2)+' كم':'';
  $('why').textContent=!best?'تعذّر الوصول ضمن شبكة التجربة بالحالة الحالية.':view.baseline_closed?'المسار الأساسي مغلق. اختير أسرع مسار متاح بعد احتساب الازدحام المتوقع.':'أقل زمن محسوب بعد احتساب الازدحام الحالي والمتوقع وتأخير نقاط الفحص.';
  $('baseinfo').textContent=base?(view.baseline_closed?'مغلق':'متصل')+' · '+fmt(base.meters/1000,2)+' كم · '+mins(base.seconds)+' دون تأخير':'غير متاح';
  $('reports').replaceChildren(...view.reports.map(r=>{
    const card=node('article',null,'report'),head=node('div',null,'reporthead'),facts=node('div',null,'facts'),foot=node('footer'),btn=node('button','تعديل');
    head.append(node('b',r.name),node('span',stateNames[r.state],'badge '+r.state));
    for(const [label,value] of [['الازدحام الآن',r.traffic],['توقّع +٣٠ دقيقة',r.forecast]]){
      const item=node('div');item.append(node('span',label),node('b',levels[value]));facts.append(item);
    }
    btn.onclick=()=>edit(r);foot.append(node('span',r.source+' · '+time(r.updated)),btn);
    card.append(head,facts,foot);return card;
  }));
  const msg=view.healthcare;
  const fields=[['حالة الاستلام',msg.status==='route_ready'?'وصل المسار المقترح':'وصل تنبيه تعذّر التوجيه'],['سيارة الإسعاف',msg.vehicle],['الوجهة',msg.destination],['زمن الوصول',best?mins(msg.eta_seconds):'غير متاح'],['آخر تحديث',time(msg.received_at)],['إصدار المسار',fmt(msg.revision)]];
  $('inbox').replaceChildren(...fields.map(([k,v])=>{const item=node('div');item.append(node('small',k),node('b',v));return item;}));
  draw();
}
function pick(on){
  picking=on;$('pick').classList.toggle('on',on);document.body.classList.toggle('picking',on);
  $('pick').textContent=on?'إلغاء اختيار الموقع':'⌖  تحديد الإسعاف على الخريطة';
  $('feedback').textContent=on?'اضغط على شارع في وسط الخليل لتسجيل بلاغ الطوارئ.':'';
}
async function update(path,payload){
  if(sending)return false;
  sending=true;$('dest').disabled=true;
  try{
    const data=await request(path,payload);pick(false);render(data);fit();return true;
  }catch(e){$('feedback').textContent=e.message;if(view)$('dest').value=view.destination;return false;}
  finally{sending=false;$('dest').disabled=false;}
}
$('pick').onclick=()=>{pick(!picking);if(picking&&window.innerWidth<850)$('map').scrollIntoView({block:'center'});};
map.on('click',e=>{if(picking&&view)update('/api/emergency/ambulance',{point:[e.latlng.lat,e.latlng.lng],destination:$('dest').value});});
$('dest').onchange=()=>{if(view)update('/api/emergency/ambulance',{point:view.ambulance,destination:$('dest').value});};
$('fit').onclick=fit;
$('close').onclick=()=>$('edit').close();
$('reportform').onsubmit=async e=>{
  e.preventDefault();const ok=await update('/api/mobility/report',{id:editId,state:$('state').value,traffic:$('traffic').value,forecast:$('forecast').value});
  $('edit').close();if(!ok)$('feedback').scrollIntoView({block:'center'});
};
async function refresh(){
  try{const data=await request('/api/mobility');const first=!view;if(first||data.revision>view.revision){render(data);if(first)fit();}}
  catch(e){$('feedback').textContent=e.message;}
}
refresh();setInterval(()=>{if(!sending&&!picking&&!$('edit').open)refresh();},4500);

