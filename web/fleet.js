'use strict';
const glyph={
 grid:'<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
 route:'<circle cx="5" cy="18" r="2"/><circle cx="19" cy="6" r="2"/><path d="M7 18h8a3 3 0 000-6H9a3 3 0 010-6h8"/>',
 roads:'<path d="M7 3L3 21M17 3l4 18M12 4v3m0 3v4m0 3v3"/>',
 inbox:'<path d="M4 5h16l2 11v4H2v-4zM3 15h5l2 3h4l2-3h5"/>',
 truck:'<path d="M2 5h12v12H2zM14 9h4l4 4v4h-8"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="18" r="2"/>',
 drop:'<path d="M12 2s-7 8-7 13a7 7 0 0014 0c0-5-7-13-7-13zM9 15a3 3 0 003 3"/>',
 bus:'<rect x="4" y="3" width="16" height="16" rx="3"/><path d="M4 12h16M12 5v7M7 19v2m10-2v2M7 15h1m8 0h1"/>',
 ambulance:'<path d="M2 6h12v11H2zM14 9h4l4 5v3h-8M6 11h4M8 9v4"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="18" r="2"/>',
 leaf:'<path d="M4 18c-1-9 4-14 16-14 0 10-4 16-13 15M3 21L15 9"/>',
 shield:'<path d="M12 2l8 3v6c0 5-3 8-8 11-5-3-8-6-8-11V5zM12 8v7m-3-3h6"/>',
 pin:'<path d="M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1116 0z"/><circle cx="12" cy="10" r="2.5"/>',
 flag:'<path d="M5 21V3m0 1c5-4 8 4 15 0v10c-7 4-10-4-15 0"/>',
 fit:'<path d="M3 9V3h6m6 0h6v6M3 15v6h6m6 0h6v-6"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 layers:'<path d="M2 8l10-5 10 5-10 5zM3 12l9 5 9-5M3 16l9 5 9-5"/>',
 arrow:'<path d="M20 12H4m6-6l-6 6 6 6"/>',check:'<path d="M4 12l5 5L20 6"/>',
 alert:'<path d="M12 3L2 20h20zM12 9v5m0 2v1"/>', plus:'<path d="M12 4v16M4 12h16"/>'
};
const ic=k=>'<svg aria-hidden="true" class="ic" viewBox="0 0 24 24">'+glyph[k]+'</svg>';
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pages={'/':['نظرة عامة','خريطة الأسطول والمهام الجارية في وسط الخليل.','grid'],'/fleet':['المركبات والمهام','اختر مركبة لفتح مسارها وإدارة محطاتها.','truck'],'/dispatch':['تخطيط الرحلة','راجع المسار المقترح ومحطات الخدمة وزمن الوصول.','route'],'/roads':['حالة الطرق','تابع حواجز الخليل التجريبية وحدّث الازدحام الحالي والمتوقّع.','roads'],'/inbox':['وارد القطاعات','رسائل التوجيه التي استلمتها القطاعات في النظام المحلي.','inbox']};
pages['/agents']=['وكلاء النقل','توقّع الازدحام وسجل الرسائل في وقت المحاكاة.','layers'];
const path=location.pathname==='/'?'/':location.pathname.replace(/\/$/,'');
const page=pages[path]||pages['/'];
const $=id=>document.getElementById(id);
const n=x=>Number(x).toLocaleString('ar-PS',{maximumFractionDigits:1});
const when=x=>new Date(x).toLocaleString('ar-PS',{timeZone:'Asia/Hebron',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'});
const mins=x=>n(Math.ceil(x/60))+' د';
const states={ready:'مسار جاهز',done:'اكتملت المهمة',blocked:'تعذّر الوصول',open:'سالك',closed:'مغلق',slow:'تأخير'};
const traffic={clear:'خفيف',busy:'متوسط',heavy:'شديد'};
const badge=k=>'<span class="badge '+(['closed','blocked'].includes(k)?'danger':k==='slow'?'warn':'')+'">'+states[k]+'</span>';
const iconbox=j=>'<span class="tileicon" style="--c:'+j.color+'">'+ic(j.icon)+'</span>';
const href=j=>'/dispatch?sector='+j.sector;
const btn=(id,txt,icon,primary=false)=>'<button id="'+id+'" class="'+(primary?'primary':'')+'">'+(icon?ic(icon):'')+txt+'</button>';
const opt=(obj,sel)=>Object.entries(obj).map(([k,v])=>'<option value="'+esc(k)+'" '+(k===sel?'selected':'')+'>'+esc(v)+'</option>').join('');
let data,map,over,mode='',field='',busy=false,chosen=new URLSearchParams(location.search).get('sector')||'water';
let filter='all',roadId,dialogMode='';
let vehicles=[],animation=0,segments=[];
function elapsed(job){
 return Math.max(0,(job.playback.now-job.playback.since+(performance.now()-job.localStart)/1000)*job.playback.rate);
}
function animate(){
 for(const {job,marker} of vehicles){
  const events=job.best?.timeline;
  if(!events?.length)continue;
  const t=elapsed(job), e=events.find(x=>x.end>t)||events[events.length-1];
  const f=Math.max(0,Math.min(1,(t-e.start)/(e.end-e.start||1)));
  marker.setLatLng(e.p.map((v,i)=>v+(e.q[i]-v)*f));
  if(path==='/dispatch'&&$('motionLabel')){
   $('motionLabel').textContent=t>=events[events.length-1].end?'اكتملت الجولة':e.road?'المركبة على الطريق':'تقديم الخدمة في المحطة';
  }
 }
 if(vehicles.length)animation=requestAnimationFrame(animate);
}
function chooseClosure(){
 const j=getJob(),t=elapsed(j),events=j.best?.timeline||[];
 const current=events.find(e=>e.end>t);
 const seen=new Set();
 segments=events.filter(e=>{
  if(!e.road||e.end<=t||e.a.includes(':')||seen.has(e.road))return false;
  seen.add(e.road);return true;
 }).sort((a,b)=>Number(a.road===current?.road)-Number(b.road===current?.road));
 if(!segments.length){$('error').textContent='لا توجد مقاطع متبقية للإغلاق.';return;}
 dialogMode='closure';$('dialogTitle').textContent='إغلاق طريق على مسار الجولة';
 $('inputs').innerHTML='<label for="segment">المقطع المراد إغلاقه</label><select id="segment">'+segments.map((e,i)=>'<option value="'+i+'">'+esc(e.name)+' · '+(current?.road===e.road?'المقطع الحالي':'أمام المركبة')+' · '+n(i+1)+'</option>').join('')+'</select>';
 $('dialog').showModal();
}
function getJob(){return data.jobs.find(j=>j.sector===chosen)||data.jobs[0];}
function routeSketch(job) {
 const points=job.best?.coordinates||[];
 if(points.length<2)return '';
 const xs=points.map(p=>p[1]*.852), ys=points.map(p=>-p[0]);
 const x0=Math.min(...xs), y0=Math.min(...ys);
 const dx=Math.max(...xs)-x0, dy=Math.max(...ys)-y0;
 const scale=Math.min(270/Math.max(dx,.00001),62/Math.max(dy,.00001));
 const plot=(x,y)=>[(300-dx*scale)/2+(x-x0)*scale,(82-dy*scale)/2+(y-y0)*scale];
 const coords=xs.map((x,i)=>plot(x,ys[i]));
 const path=coords.map(p=>p.map(v=>v.toFixed(1)).join(',')).join(' ');
 const circles=job.best.stops.map(s=>plot(s.point[1]*.852,-s.point[0])).map(([x,y])=>'<circle cx="'+x+'" cy="'+y+'" r="3.7"/>').join('');
 return '<svg class="sketch" aria-label="رسم مسار المهمة ومحطاتها" viewBox="0 0 300 82"><polyline points="'+path+'"/>'+circles+'</svg>';
}
function card(j) {
 return '<a class="sectorcard" style="--accent:'+j.color+'" href="'+href(j)+'"><div class="toolrow"><span class="row">'+iconbox(j)+'<b>'+j.name+'</b></span>'+badge(j.status)+'</div>'+routeSketch(j)+'<h2>'+j.title+'</h2><small>'+j.vehicle_type+' · <bdi>'+j.vehicle+'</bdi></small><div class="toolrow"><span>'+n(j.stops.length)+' محطات · '+(j.best?mins(j.best.seconds)+' للجولة':'غير متاح')+'</span>'+ic('arrow')+'</div></a>';
}
function listRow(j){return '<a class="routeRow" href="'+href(j)+'"><span class="row">'+iconbox(j)+'<span><b>'+j.title+'</b><small>'+j.name+' · '+j.vehicle+'</small></span></span><span>'+(j.best?mins(j.best.seconds):badge(j.status))+'</span></a>';}
function metric(icon,label,count,color){return '<div class="metric">'+iconbox({icon,color})+'<div><b>'+n(count)+'</b><small>'+label+'</small></div></div>';}
function mapPanel(title,detail){return '<section class="panel"><div class="panelhead"><h2>'+title+'</h2>'+btn('fit','احتواء الخريطة','fit')+'</div><div class="forecastControls">'+clockControls()+'<label><input type="checkbox" id="forecastLayer" '+(showForecast?'checked':'')+'> توقّع الشوارع بعد ٣٠ دقيقة</label><span class="forecastKey"><b>أحمر · شديد</b> / <b>برتقالي · متوسط</b> / أزرق رمادي · خفيف</span><small>اضغط على مقطع ملوّن لعرض سبب التوقّع.</small></div><div id="map" class="map"></div><div id="tilemsg" class="maptext"></div><div class="legend">'+(detail?'<span><i></i> المسار المقترح</span><span>خط متقطّع · بديل سالك</span>':'<span>'+ic('truck')+' مركبات القطاعات</span>')+'<span>'+ic('roads')+' حواجز الخليل</span></div></section>';}
let focusSector='all',stopMarkers=[];
function dashboard() {
 const options={all:'جميع المسارات',...Object.fromEntries(data.jobs.map(j=>[j.sector,j.name]))};
 const focus='<div class="mapfilter"><label for="mapsector">اختر مركبة القطاع</label><select id="mapsector">'+opt(options,focusSector)+'</select></div>';
 const metrics=metric('truck','مركبات الخدمة',data.jobs.length,'#28735b')+metric('route','جولات جاهزة',data.jobs.filter(j=>j.status==='ready').length,'#3975a4')+metric('pin','محطات متبقية',data.jobs.reduce((s,j)=>s+j.stops.length,0),'#986932')+metric('alert','نقاط مغلقة',data.reports.filter(r=>r.state==='closed').length,'#ba5752');
 return '<div class="metrics">'+metrics+'</div><div class="grid overview"><section class="mapframe">'+focus+mapPanel('خريطة العمليات',false)+'</section><section class="panel"><div class="panelhead"><h2>جولات القطاعات</h2><a href="/fleet">الأسطول ←</a></div>'+data.jobs.map(listRow).join('')+'</section></div>'+durationPanel();
}
function durationPanel(){
 const max=Math.max(1,...data.jobs.map(j=>j.best?.seconds||0));
 return '<section class="panel durations"><div class="panelhead"><h2>زمن الجولات</h2><span class="key"><i></i> قيادة <i></i> خدمة بالمواقع</span></div><div class="bars">'+data.jobs.map(j=>{
  const b=j.best;if(!b)return '<a href="'+href(j)+'">'+j.name+' · تعذّر الوصول</a>';
  return '<a href="'+href(j)+'"><b>'+j.name+'</b><span class="track"><i style="width:'+100*b.drive_seconds/max+'%"></i><i style="width:'+100*b.service_seconds/max+'%"></i></span><strong>'+mins(b.seconds)+'</strong></a>';
 }).join('')+'</div></section>';
}
function visitList(j) {
 const visits=j.upcoming?.stops||j.upcoming_stops||j.best?.stops||j.stops;
 return visits.map((s,i)=>'<button class="visit" data-visit="'+i+'"><span class="seq">'+n(i+1)+'</span><span><b>'+esc(s.name)+'</b><small>'+esc(s.work||'محطة خدمة')+(s.service?' · '+mins(s.service)+' خدمة':'')+'</small></span><strong>'+(s.eta!=null?'+'+mins(s.eta):'—')+'</strong></button>').join('');
}
function dispatch(){
 const j=getJob(),best=j.upcoming||j.best;
 const select='<div class="toolrow"><label for="sector">مهمة القطاع</label><select id="sector">'+opt(Object.fromEntries(data.jobs.map(x=>[x.sector,x.name+' · '+x.vehicle])),j.sector)+'</select></div>';
 const numbers=best?'<div class="journeyStats"><div><small>إجمالي الجولة</small><b>'+mins(best.seconds)+'</b></div><div><small>قيادة</small><b>'+mins(best.drive_seconds)+'</b></div><div><small>خدمة</small><b>'+mins(best.service_seconds)+'</b></div></div>':'<p>تعذّر الوصول ضمن البلاغات الحالية.</p>';
 const baseline=j.status==='done'?'انتهت الجولة السابقة':j.base?'الأساسي دون بلاغات · '+n(j.base.meters/1000)+' كم · '+mins(j.base.drive_seconds)+' قيادة':'المسار الأساسي غير متاح';
 const compare='<div class="comparison"><b>المقترح · '+(best?n(best.meters/1000)+' كم':'غير متاح')+'</b><span>'+baseline+'</span></div>';
 const hospital=j.sector==='healthcare'?'<label for="hospital">مستشفى الاستقبال</label><select id="hospital">'+opt(data.hospitals,data.destination)+'</select>':'';
 const buttons=j.playback?'<p class="muted" role="status">'+esc(j.playback.notice)+' · سرعة العرض ×١٢</p><b id="motionLabel">'+(best?'المركبة على الطريق':'متوقفة')+'</b>'+(best?btn('closeRoad','إغلاق طريق على المسار','roads'):''): (j.status==='ready'?btn('start','تشغيل الجولة','route',true):'')+btn('move','تحديد موقع المركبة','pin')+(j.sector==='healthcare'?'':btn('add','إضافة محطة','plus')+(j.status==='ready'?btn('arrive','تأكيد الوصول','check'):''))+(j.status==='done'?btn('reset','جولة جديدة','route'):'');
 return select+'<div id="hint" class="hint"></div><div class="grid planner">'+mapPanel(j.title,true)+'<section class="panel"><div class="panelhead"><span class="row">'+iconbox(j)+'<b>'+j.vehicle_type+' · <bdi>'+j.vehicle+'</bdi></b></span>'+badge(j.status)+'</div><div class="bodypad">'+numbers+compare+'<h2>تتابع المحطات</h2>'+visitList(j)+(j.finished.length?'<p class="muted">تمت زيارة '+j.finished.map(esc).join('، ')+'</p>':'')+hospital+'<div class="buttons">'+buttons+'</div></div></section></div>';
}
function clockControls(){
 const a=data.agents;
 const days=['الأحد','الاثنين','الثلاثاء','الأربعاء','الخميس','الجمعة','السبت'];
 const times=Array.from({length:48},(_,i)=>String(Math.floor(i/2)).padStart(2,'0')+':'+(i%2?'30':'00'));
 return '<div class="buttons"><label>يوم المحاكاة <select id="simDay">'+opt(days,String(a.clock.day))+'</select></label><label>الوقت في الخليل <select id="simTime">'+opt(times,String(a.clock.slot))+'</select></label>'+btn('forecastRun','تطبيق الوقت وحساب التوقّع','clock',true)+'</div>';
}
function agentView(){
 const a=data.agents, selectors=clockControls();
 const groups={school:'محيط المدارس',work:'مناطق العمل',mixed:'منطقة مدارس وأعمال',market:'محيط الأسواق'};
 const cards=Object.entries(groups).map(([id,name])=>{
  const values=Object.values(a.forecast).filter(f=>f.zone===id);
  if(!values.length)return '';
  const pct=Math.round(values.reduce((s,v)=>s+v.percent,0)/values.length);
  return '<div class="sectorcard"><h2>'+name+'</h2><b>'+n(pct)+'٪ إشغال متوقّع</b><progress value="'+pct+'" max="100"></progress><small>'+n(values.length)+' مقاطع · توقّع النصف ساعة القادمة</small></div>';
 }).join('');
 const names={T1:'مراقبة الحركة',T2:'مراجعة حالة الطرق',T3:'توقّع الازدحام',T4:'حساب المسار',T5:'تنسيق النقل'};
 const details=Object.entries(a.forecast).map(([road,v])=>{
  const obs=a.observed[road];const label=a.streets[road].name;
  return '<tr><td>'+esc(label)+'</td><td>'+groups[v.zone]+'</td><td>'+(obs.missing?'قراءة مفقودة':n(obs.percent)+'٪')+'</td><td>'+n(v.percent)+'٪ · '+traffic[v.forecast]+'</td></tr>';
 }).join('');
 const sensors='<details class="panel section"><summary class="bodypad">قراءات T1 وتوقّعات T3 حسب المقطع</summary><div class="scroll"><table><thead><tr><th>المقطع</th><th>المنطقة</th><th>الرصد التجريبي الحالي</th><th>التوقع بعد ٣٠ دقيقة</th></tr></thead><tbody>'+details+'</tbody></table></div></details>';
 const rows=a.trace.map(msg=>'<tr><td>'+esc(names[msg.sender]||msg.sender)+'</td><td>'+esc(names[msg.receiver]||msg.receiver)+'</td><td><bdi>'+esc(msg.type)+'</bdi></td></tr>').join('');
 return '<section class="panel bodypad"><h2>وقت المحاكاة</h2>'+selectors+'<p>يستخدم التوقّع سجل إشغال تجريبي لأربعة أسابيع وقراءة الحركة المتاحة.</p></section><div class="cards section">'+cards+'</div>'+sensors+'<section class="panel section"><div class="panelhead"><h2>رسائل هذه الدورة</h2></div><div class="scroll"><table><thead><tr><th>المرسل</th><th>المستلم</th><th>الرسالة</th></tr></thead><tbody>'+rows+'</tbody></table></div></section>';
}
const gateLabels={open:'سالك',slow:'أزمة',closed:'مغلق'};
function gateLabel(gate){
 if(gate.state!=='slow'||!Number.isFinite(gate.delay_s))return gateLabels[gate.state];
 const minutes=Math.floor(gate.delay_s/60),seconds=gate.delay_s%60;
 return 'أزمة · +'+n(minutes)+' د'+(seconds?' '+n(seconds)+' ث':'');
}
function gateRefresh(gate){
 return gate.valid_until?'التحديث القادم '+when(gate.valid_until):'';
}
function roads(){
 const gates=data.reports.filter(r=>r.scope==='checkpoint');
 const roads=data.reports.filter(r=>r.scope!=='checkpoint');
 const totals=Object.entries(gateLabels).map(([key,name])=>
  '<span class="gateStatus '+key+'">'+n(gates.filter(r=>r.state===key).length)+' '+name.split(' · ')[0]+'</span>').join('');
 function row(r){
  const label=r.scope==='checkpoint'?gateLabel(r):states[r.state];
  return '<article class="gateRow"><button class="gateName" data-focus="'+esc(r.id)+'">'+esc(r.name)+
   '<small>'+when(r.updated)+'</small></button><span class="gateStatus '+r.state+'">'+label+
   '</span><button data-edit="'+esc(r.id)+'">تعديل</button></article>';
 }
 return '<div class="grid">'+mapPanel('خريطة حالة الطرق',false)+
  '<section class="panel"><div class="panelhead"><h2>حواجز الخليل</h2><small>حالات تجريبية</small></div>'+
  '<div class="gateTotals"><small class="gateRefresh">'+esc(gateRefresh(gates[0]||{}))+'</small>'+totals+'</div><div class="gateList">'+gates.map(row).join('')+
  (roads.length?'<h2 class="bodypad">بلاغات الشوارع</h2>'+roads.map(row).join(''):'')+'</div></section></div>';
}
function inbox(){const rows=data.messages.filter(m=>filter==='all'||m.sector===filter);return '<div class="toolrow"><label for="filter">القطاع المستلم</label><select id="filter">'+opt({all:'جميع القطاعات',...Object.fromEntries(data.jobs.map(j=>[j.sector,j.name]))},filter)+'</select></div><section class="panel scroll"><table><thead><tr><th>القطاع</th><th>المهمة</th><th>المركبة</th><th>الحالة</th><th>زمن الوصول</th><th>سبب التحديث</th><th>وقت الرسالة</th><th>الإصدار</th></tr></thead><tbody>'+rows.map(m=>'<tr><td>'+m.name+'</td><td><a href="/dispatch?sector='+m.sector+'">'+m.title+'</a></td><td dir="ltr">'+m.vehicle+'</td><td>'+badge(m.status)+'</td><td>'+(m.eta==null?'—':mins(m.eta))+'</td><td>'+esc(m.reason||'تحديث الخطة')+(m.checkpoints||[]).map(g=>'<small class="receiptForecast">'+esc(g.name)+' · '+gateLabel(g)+'</small>').join('')+(m.forecast_time?'<small class="receiptForecast">توقّع '+esc(m.forecast_time.slice(11,16))+' · '+esc((m.forecast_roads||[]).filter(r=>r.level!=='clear').map(r=>r.name+' ('+traffic[r.level]+')').join('، ')||'لا مقاطع بتوقّع ازدحام على المسار')+'</small>':'')+'</td><td>'+when(m.updated)+'</td><td>'+m.version+'</td></tr>').join('')+'</tbody></table></section>';}
function marker(pt,html,color,title,click){
 const content=document.createElement('span');content.textContent=title;
 const m=L.marker(pt,{title,icon:L.divIcon({className:'pin',html:'<span style="background:'+color+';width:100%;height:100%;border-radius:8px;display:grid;place-items:center">'+html+'</span>',iconSize:[30,30],iconAnchor:[15,15]})}).addTo(over).bindTooltip(content);
 if(click)m.on('click',click);return m;
}
let showForecast=true;
function drawForecast(){
 const a=data.agents, layer=L.featureGroup();
 map.createPane('forecastStreets').style.zIndex=390;
 const colors={heavy:'#bb2949',busy:'#dc8520',clear:'#7795a7'};
 for(const [road,v] of Object.entries(a.forecast)){
  const street=a.streets[road], obs=a.observed[road];
  L.polyline(street.lines,{pane:'forecastStreets',color:colors[v.forecast],weight:4,opacity:v.forecast==='clear'?.48:.84,interactive:false}).addTo(layer);
  const line=L.polyline(street.lines,{pane:'forecastStreets',weight:12,opacity:0,bubblingMouseEvents:false}).addTo(layer);
  const content=document.createElement('div');
  content.dir='rtl';
  for(const [tag,value] of [
   ['strong',street.name+' · ازدحام '+traffic[v.forecast]],
   ['p','الرصد '+a.timestamp.slice(11,16)+' · '+(obs.missing?'القراءة مفقودة':n(obs.percent)+'٪ إشغال')],
   ['p','التوقّع '+v.valid_until.slice(11,16)+' · '+n(v.percent)+'٪ إشغال'],
   ['p',v.reason],['small','المصدر · سجل تجريبي لأربعة أسابيع']]){
    const el=document.createElement(tag);el.textContent=value;content.append(el);
  }
  line.bindTooltip(esc(street.name)+' · '+traffic[v.forecast]).bindPopup(content);
  line.on('click',e=>{
   if(mode||path==='/'&&focusSector!=='all'&&document.getElementById('placeOnClick')?.checked){
    line.closePopup();
    map.fire('click',{latlng:e.latlng});
   }
  });
 }
 if(showForecast)layer.addTo(map);
 $('forecastLayer').onchange=e=>{
  showForecast=e.target.checked;
  if(showForecast)layer.addTo(map);else layer.remove();
 };
 return layer;
}
function setupMap(){
 map=L.map('map',{scrollWheelZoom:false});L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}).on('tileerror',()=>{$('tilemsg').textContent='تعذّر تحميل جزء من خلفية الخريطة.';}).addTo(map);
 over=L.featureGroup().addTo(map);
 const predictions=drawForecast();
 const detail=path==='/dispatch',focused=detail||path==='/'&&focusSector!=='all';
 const j=detail?getJob():data.jobs.find(job=>job.sector===focusSector);
 let tripBounds;
 if(focused){
  const proposed=j.upcoming||j.best;
  const stops=proposed?.stops?.length?proposed.stops:j.upcoming_stops||j.stops;
  tripBounds=L.latLngBounds([j.origin,...stops.map(s=>s.point),...(proposed?.coordinates||[])]);
  const colors=['#226bb0','#b76a1c'];
  const alternatives=j.alternatives||[];
  alternatives.forEach((r,i)=>{
   tripBounds.extend(L.latLngBounds(r.coordinates));
   L.polyline(r.coordinates,{interactive:false,color:colors[i],weight:6,dashArray:i?'2 7':'8 7'}).addTo(over).bindTooltip('البديل '+n(i+1));
  });
  for(const [r,style] of [[proposed,{color:'white',weight:7}],[proposed,{color:'#007c50',weight:4}]]){
   if(r?.coordinates.length>1)L.polyline(r.coordinates,{...style,interactive:false}).addTo(over);
  }
  stopMarkers=stops.map((s,i)=>{
   const pin=marker(s.point,n(i+1),j.color,s.name);
   if(i===stops.length-1){pin.getTooltip().options.permanent=true;pin.openTooltip();}
   return pin;
  });
  const info=document.createElement('div');info.className='tripCaption';
  const title=document.createElement('b');title.textContent=j.name+' · '+(j.status==='done'?'انتهت الجولة':j.title);
  const summary=document.createElement('span');summary.textContent=proposed?.coordinates.length?
   'المسار الأخضر إلى '+stops.map(s=>s.name).join(' ← ')+' · '+mins(proposed.drive_seconds)+' قيادة':
   j.status==='done'?'حدّد موقع المركبة أو ابدأ جولة جديدة لرسم المسار.':'تعذّر الوصول إلى محطات القطاع ضمن بلاغات الطرق الحالية.';
  info.append(title,summary);
  for(const gate of j.checkpoints||[]){
   const note=document.createElement('span');
   note.textContent=gate.name+' · '+(gate.used?gateLabel(gate):'المسار الأساسي يمرّ بالنقطة · '+gateLabel(gate));
   info.append(note);
  }
  if(j.closed_on_baseline?.length&&!j.checkpoints?.some(g=>g.state==='closed')){
   const note=document.createElement('span');note.textContent='الطريق الأساسي متأثر بإغلاق '+j.closed_on_baseline.join('، ')+'.';info.append(note);
  }
  if(proposed?.coordinates.length>1&&!alternatives.length){
   const note=document.createElement('span');note.textContent='لم يظهر بديل سالك مختلف لنفس تتابع المحطات ضمن شبكة التجربة.';info.append(note);
  }
  alternatives.forEach((r,i)=>{
   const item=document.createElement('div');item.style.borderInlineStart='4px solid '+colors[i];item.style.paddingInlineStart='8px';
   const diff=r.seconds-proposed.drive_seconds;
   const time=s=>n(Math.floor(s/60))+' د '+n(s%60)+' ث';
   const shorter=r.meters-proposed.meters;
   item.textContent='البديل '+n(i+1)+' · '+time(r.seconds)+' قيادة · '+n(r.meters/1000)+' كم. '+(diff>0?'الأخضر يوفّر '+time(diff)+(shorter>0?' ومسافته أقصر بـ '+n(shorter)+' م.':' بعد احتساب الازدحام والتأخير.'):'زمن القيادة متساوٍ تقريبًا.');
   info.append(item);
  });
  if(j.status!=='done'){
   const clear=document.createElement('button');clear.textContent='إنهاء الجولة ومسح المسارات';
   clear.onclick=()=>write('/api/fleet/clear',{sector:j.sector});info.append(clear);
  }
  if(!detail&&!j.playback){
   const label=document.createElement('label'),place=document.createElement('input');
   place.type='checkbox';place.id='placeOnClick';place.checked=true;
   label.append(place,' تحديد موقع المركبة بالنقر على الشارع وحساب المسارات');
   info.prepend(label);
   map.on('click',e=>{if(place.checked)write('/api/fleet/move',{sector:j.sector,point:[e.latlng.lat,e.latlng.lng]});});
  }
  $('map').after(info);
 } else if(path==='/'){
  for(const trip of data.jobs.filter(v=>focusSector==='all'||v.sector===focusSector)){
   if(trip.best?.coordinates.length>1)L.polyline(trip.best.coordinates,{interactive:false,color:trip.color,weight:focusSector==='all'?4:6,opacity:.85}).addTo(over).bindTooltip(trip.title);
  }
 }
 const pins=new Map();
 for(const r of data.reports){
  if(r.scope!=='checkpoint'){
   pins.set(r.id,marker(r.point,ic('roads'),{open:'#387954',closed:'#b7493e',slow:'#ad782a'}[r.state],r.name+' · '+states[r.state],()=>edit(r)));
   continue;
  }
  const properties={...r,displayState:gateLabel(r),refreshText:gateRefresh(r),status:r.state==='slow'?'congested':r.state,updated:when(r.updated)};
  const pin=darbMarker({id:r.id,properties,geometry:{coordinates:[...r.point].reverse()}},()=>edit(r));
  pin.addTo(over);
  const tooltip=document.createElement('span');
  tooltip.textContent=r.name+' · '+gateLabel(r)+' · محاكاة';
  pin.bindTooltip(tooltip);
  pins.set(r.id,pin);
 }
 document.querySelectorAll('[data-focus]').forEach(button=>button.onclick=()=>{
  const pin=pins.get(button.dataset.focus);
  map.setView(pin.getLatLng(),17,{animate:false});
  if(pin.getPopup())pin.openPopup();else pin.openTooltip();
  if(innerWidth<800)$('map').scrollIntoView({block:'center'});
 });
 if(path!=='/roads')(detail?[j]:data.jobs.filter(v=>focusSector==='all'||v.sector===focusSector)).forEach(v=>{
  const pin=marker(v.origin,ic(v.icon),v.color,v.title+' · '+v.vehicle,detail?null:()=>location.assign(href(v)));
  if(v.playback)vehicles.push({job:v,marker:pin});
 });
 animate();
 const fit=()=>{
  let bounds=tripBounds||over.getBounds().extend(predictions.getBounds());
  if(path==='/'&&!focused){
   const locations=data.jobs.flatMap(job=>[job.origin,...(job.best?.coordinates||[])]);
   if(locations.length)bounds=L.latLngBounds(locations);
  }
  map.fitBounds(bounds,{padding:[40,40],maxZoom:17});
 };fit();$('fit').onclick=fit;
 if(detail)map.on('click',e=>{if(mode)write('/api/fleet/'+mode,{sector:j.sector,name:field,point:[e.latlng.lat,e.latlng.lng]});});
}
function setMode(next,name=''){
 mode=mode===next?'':next;field=name;$('map').classList.toggle('pickmode',!!mode);
 $('hint').textContent=mode?'اضغط على شارع لتثبيت '+(mode==='move'?'موقع المركبة.':'محطة «'+field+'».')+' اضغط Esc للإلغاء.':'';
 if(mode&&innerWidth<800)$('hint').scrollIntoView({block:'start'});
}
function edit(r){
 roadId=r.id;dialogMode='report';$('dialogTitle').textContent=r.name;
 if(r.scope==='checkpoint'){
  $('inputs').innerHTML='<label>حالة الحاجز التجريبية<select id="state">'+opt(gateLabels,r.state)+'</select></label><p>البلاغ اليدوي ساري حتى التحديث القادم. تبدأ الأزمة الجديدة بتأخير ٤ دقائق.</p>';
 }else $('inputs').innerHTML=[['state','حالة الطريق',{open:'سالك',slow:'تأخير',closed:'مغلق'}],['traffic','الازدحام الآن',traffic]].map(([k,label,opts])=>'<label for="'+k+'">'+label+'</label><select id="'+k+'">'+opt(opts,r[k])+'</select>').join('');
 $('dialog').showModal();
}
function render(){
 cancelAnimationFrame(animation);vehicles=[];
 if(map){map.remove();map=null;}mode='';
 const app=$('app');app.innerHTML=path==='/agents'?agentView():path==='/fleet'?'<div class="cards">'+data.jobs.map(card).join('')+'</div>':path==='/dispatch'?dispatch():path==='/roads'?roads():path==='/inbox'?inbox():dashboard();
 app.setAttribute('aria-busy','false');if($('map'))setupMap();
 if($('mapsector'))$('mapsector').onchange=e=>{focusSector=e.target.value;render();};
 document.querySelectorAll('[data-visit]').forEach(button=>button.onclick=()=>{
  const marker=stopMarkers[Number(button.dataset.visit)];
  if(!marker)return;
  document.querySelectorAll('[data-visit]').forEach(b=>b.classList.toggle('selected',b===button));
  map.setView(marker.getLatLng(),17);marker.openTooltip();
  if(innerWidth<700)$('map').scrollIntoView({block:'center'});
 });
 if($('forecastRun'))$('forecastRun').onclick=()=>write('/api/agents/clock',{day:Number($('simDay').value),slot:Number($('simTime').value)});
 if($('sector'))$('sector').onchange=e=>location.assign('/dispatch?sector='+e.target.value);
 if($('filter'))$('filter').onchange=e=>{filter=e.target.value;render();};
 if($('move'))$('move').onclick=()=>setMode('move');
 if($('start'))$('start').onclick=()=>write('/api/fleet/start',{sector:getJob().sector});
 if($('closeRoad'))$('closeRoad').onclick=chooseClosure;
 if($('hospital')&&getJob().playback)$('hospital').disabled=true;
 if($('add'))$('add').onclick=()=>{dialogMode='stop';$('dialogTitle').textContent='محطة جديدة';$('inputs').innerHTML='<label for="stopName">اسم المحطة</label><input id="stopName" required maxlength="60" autocomplete="off">';$('dialog').showModal();};
 if($('arrive'))$('arrive').onclick=()=>write('/api/fleet/arrive',{sector:getJob().sector,version:getJob().version});
 if($('reset'))$('reset').onclick=()=>write('/api/fleet/reset',{sector:getJob().sector});
 if($('hospital'))$('hospital').onchange=e=>write('/api/emergency/ambulance',{destination:e.target.value,point:getJob().origin});
 document.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>edit(data.reports.find(r=>r.id===b.dataset.edit)));
}
async function req(url,body){
 const r=await fetch(url,body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{cache:'no-store'});
 const v=await r.json();if(!r.ok)throw Error(v.error||'تعذّر تنفيذ الطلب');
 if(v.jobs)v.jobs.forEach(j=>j.localStart=performance.now());
 return v;
}
async function write(url,body){
 if(busy)return;busy=true;
 try{const result=await req(url,body);data=result.jobs?result:await req('/api/fleet');$('error').textContent='';render();}
 catch(e){$('error').textContent=e.message;}finally{busy=false;}
}
$('form').onsubmit=e=>{e.preventDefault();if(dialogMode==='stop'){const v=$('stopName').value.trim();if(!v)return;$('dialog').close();mode='';setMode('stop',v);}
 else if(dialogMode==='closure'){const e=segments[Number($('segment').value)],r=data.reports.find(x=>x.id===e.road);$('dialog').close();write('/api/mobility/report',{id:e.road,edge:[e.a,e.b],state:'closed',traffic:r?.traffic||'clear'});}
 else{const body={id:roadId,state:$('state').value,traffic:$('traffic')?.value||'clear'};
 const previous=data.reports.find(r=>r.id===roadId);
 if(previous?.scope==='checkpoint'&&previous.state==='slow'&&body.state==='slow')body.delay_s=previous.delay_s;
 $('dialog').close();write('/api/mobility/report',body);}};
$('cancel').onclick=()=>$('dialog').close();
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&mode)setMode(mode);});
$('nav').innerHTML=Object.entries(pages).map(([p,[name,,icon]])=>'<a href="'+p+'" '+(p===path?'class="on" aria-current="page"':'')+'>'+ic(icon)+name+'</a>').join('');
$('title').textContent=$('crumb').textContent=page[0];$('subtitle').textContent=page[1];document.title='مسار | '+page[0];
if(path==='/')$('headAction').innerHTML='<a class="primary" href="/dispatch">'+ic('route')+' تخطيط رحلة</a>';
async function refresh(){try{const v=await req('/api/fleet');if(busy||mode||$('dialog').open)return;
 const signature=d=>d.jobs.map(j=>j.version).join('|')+'|'+d.reports.find(r=>r.scope==='checkpoint')?.valid_until;if(!data||signature(v)!==signature(data)){data=v;render();}$('error').textContent='';}
 catch(e){$('error').textContent=e.message;}}
refresh();setInterval(()=>{if(!document.hidden&&!busy&&!mode&&!$('dialog').open)refresh();},3000);


