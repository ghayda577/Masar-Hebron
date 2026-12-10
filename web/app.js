'use strict';
const $ = id => document.getElementById(id);
const num = n => new Intl.NumberFormat('ar-PS').format(n);
const center = [31.535, 35.096];
let catalog, scene, run, timer, busy = false, map, layers;
function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}
async function api(path, body) {
  const result = await fetch('/api/' + path, body === undefined ? {} : {
    method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
  });
  if (!result.ok) throw new Error('تعذّر تنفيذ الطلب. تحقّق من تشغيل الخادم المحلي ثم أعد المحاولة.');
  return result.json();
}
function stop() { clearTimeout(timer); timer = undefined; }
function report(error) { stop(); $('notice').textContent = error.message; if (scene) render(); }
function initMap() {
  map = L.map('map', {scrollWheelZoom:false}).setView(center, 14);
  const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom:19, attribution:'&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'
  }).addTo(map);
  tiles.on('tileerror', () => { $('map-note').textContent = 'تعذّر تحميل بعض مربعات الخريطة. تحتاج خلفية OpenStreetMap إلى اتصال بالإنترنت.'; });
  tiles.on('tileload', () => { $('map-note').textContent = ''; });
  layers = L.layerGroup().addTo(map);
  $('home').onclick = () => map.setView(center, 14);
}
function steps() { return scene[$('branch').value]; }
function drawMap(done) {
  layers.clearLayers();
  let point = null, route = null, closed = false;
  for (const step of done) {
    const msg = step.json || {}, data = msg.payload || {};
    if (msg.location) point = msg.location;
    if (data.origin) point = data.origin;
    if (msg.event_type === 'transportation.road.closed') { closed = true; route = null; }
    if (msg.event_type === 'transportation.road.reopened') closed = false;
    if (data.route_id && data.geometry?.type === 'LineString') route = data.geometry;
  }
  const place = point ? [point.lat,point.lon] : center;
  const label = point ? 'موقع تجريبي في السيناريو' : 'الخليل · مركز العرض';
  L.marker(place,{title:label,icon:L.divIcon({className:'pin',html:'◎',iconSize:[32,32],iconAnchor:[16,16]})})
    .addTo(layers).bindTooltip(label);
  if (route) L.geoJSON(route,{style:{color:'#237baa',weight:5}}).addTo(layers).bindTooltip('مسار من بيانات التجربة');
  if (closed) L.polyline([[31.530,35.100],[31.534,35.098]],{color:'#bc4c43',dashArray:'7 7',weight:6})
    .addTo(layers).bindTooltip('تمثيل تقريبي للمقطع المغلق');
}
function sector(id) { return catalog.modules[catalog.agents[id]?.module]?.ar || id; }
function audience(s) {
  return [...new Set(s.steps.flatMap(x => [x.a,x.b]).filter(a=>catalog.agents[a]).map(sector))].join(' · ');
}
function choose(id, saved) {
  stop(); scene = catalog.scenarios.find(s => s.id === id); run = saved || null;
  $('scene').value = id;
  $('branch').replaceChildren(new Option('المسار الأساسي','steps'));
  if (scene.negative?.length) $('branch').add(new Option('اختبار الحالة الاستثنائية','negative'));
  $('branch').value = saved?.branch || 'steps'; render();
}
function render() {
  const items = steps(), position = run?.position || 0, last = items[position-1];
  $('status').textContent = !position ? 'جاهز للتشغيل' : position === items.length ? 'اكتملت التجربة' : timer ? 'قيد المحاكاة' : 'متوقف مؤقتًا';
  $('step-title').textContent = last?.title || scene.title;
  $('agents').textContent = last ? sector(last.a) + ' ← ' + sector(last.b) : audience(scene);
  $('progress').max = items.length; $('progress').value = position;
  $('step-count').textContent = num(position) + ' من ' + num(items.length);
  $('play').textContent = timer ? 'إيقاف مؤقت' : position === items.length ? 'إعادة التشغيل' : position ? 'متابعة التشغيل' : '▶ تشغيل السيناريو';
  $('next').disabled = busy || !!timer || position >= items.length;
  for (const id of ['scene','branch','restart','play']) $(id).disabled = busy;
  document.querySelectorAll('[data-tab]').forEach(btn=>btn.disabled=busy);
  const done = items.slice(0,position);
  drawMap(done);
  const rows = done.map((item,i)=>{
    const details = el('details',undefined,'entry');
    const heading = el('summary',num(i+1)+' · '+item.title);
    heading.append(el('small',item.stage+' · '+item.a+' → '+item.b));
    details.append(heading,el('p',item.desc));
    if(item.json) details.append(el('pre',JSON.stringify(item.json,null,2)));
    return details;
  }).reverse();
  $('timeline').replaceChildren(...(rows.length ? rows : [el('div','شغّل السيناريو لعرض رسائل الوكلاء وبيانات كل خطوة.','empty')]));
}
async function advance() {
  if (busy) return;
  busy = true; render();
  try {
    if (!run) run = await api('runs',{scenario:scene.id,branch:$('branch').value});
    if (run.position < steps().length) run = await api('runs/'+run.id+'/advance',{position:run.position});
    if (run.position === steps().length) stop();
    $('notice').textContent = '';
  } catch(e) { report(e); }
  finally { busy=false; render(); }
}
async function tick() {
  await advance();
  if (timer) timer = setTimeout(tick,850);
}
function library() {
  const q = $('search').value.trim();
  const cards = catalog.scenarios.filter(s=>(s.title+audience(s)).includes(q)).map(s=>{
    const button = el('button',undefined,'tile');
    button.append(el('small',sector(s.steps[0].a)),el('b',s.title),el('span',num(s.steps.length)+' خطوة  ←'));
    button.onclick=()=>{choose(s.id);tab('desk');};
    return button;
  });
  $('cards').replaceChildren(...(cards.length?cards:[el('p','ما في سيناريو مطابق لهذا البحث.')]));
}
async function history() {
  const rows = await api('runs');
  $('history').replaceChildren(...(rows.length ? rows.map(r=>{
    const s = catalog.scenarios.find(x=>x.id===r.scenario);
    const row = el('div',undefined,'row'), info = el('div'), button=el('button','فتح التجربة','subtle');
    info.append(el('b',s.title),el('small',new Date(r.created).toLocaleString('ar-PS')+' · '+num(r.position)+' / '+num(s[r.branch].length)));
    button.onclick=()=>{choose(r.scenario,r);tab('desk');};row.append(info,button);return row;
  }) : [el('div','سيظهر هنا سجل تجاربك المحفوظة على هذا الجهاز.','empty')]));
}
function tab(id) {
  stop(); render();
  for (const page of ['desk','library','history']) $(page).hidden=page!==id;
  document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('active',b.dataset.tab===id));
  $('heading').textContent={desk:'غرفة العمليات',library:'مكتبة السيناريوهات',history:'سجل التشغيل'}[id];
  $('sub').textContent={desk:'تابع خريطة الخليل واختبر تواصل قطاعات المدينة خطوة بخطوة.',library:'اختر تجربة لاستعراض أدوار القطاعات والرسائل المتبادلة بينها.',history:'استعرض تجاربك السابقة وتابع من آخر خطوة محفوظة.'}[id];
  if(id==='library') library();
  if(id==='history') history().catch(report);
  if(id==='desk') map.invalidateSize();
}
async function start() {
  catalog = await api('catalog'); initMap();
  const sectors = Object.keys(catalog.modules).filter(id => id !== 'platform');
  const stats = [[catalog.scenarios.length,'سيناريو تكامل','▷'],[sectors.length,'قطاعات المدينة','▦'],
    [Object.values(catalog.agents).filter(x=>x.module==='transportation').length,'وكلاء النقل','⌘'],[catalog.scenarios.reduce((n,s)=>n+s.steps.length,0),'خطوة محاكاة','≋']];
  for(const [n,label,icon] of stats) {
    const card=el('div',undefined,'stat'), info=el('div');info.append(el('b',num(n)),el('small',label));
    card.append(el('span',icon,'icon'),info);$('stats').append(card);
  }
  catalog.scenarios.forEach(s=>$('scene').add(new Option(s.title,s.id)));
  choose('SCN-water-road-01');
  $('scene').onchange=()=>choose($('scene').value);
  $('branch').onchange=$('restart').onclick=()=>{stop();run=null;render();};
  $('next').onclick=advance;
  $('play').onclick=()=>{if(timer){stop();render();return;}if(run?.position===steps().length)run=null;timer=setTimeout(tick,0);render();};
  $('search').oninput=library;
  document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>tab(b.dataset.tab));
}
start().catch(report);

