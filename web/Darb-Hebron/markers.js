function darbMarker(feature, onEdit){
  const states={
    unknown:['#64748B','غير معروفة','M10 2h4v2h6l3 3-3 3h-6v2h6v6h-6v4h-4v-4H4l-3-3 3-3h6v-2H4V4h6z'],
    open:['#3A7C07','سالك','M5 4h14l3 9v7h-4v-2H6v2H2v-7zm2 2-2 6h14l-2-6zM5 14v2h3v-2zm11 0v2h3v-2z'],
    congested:['#FA5F12','مزدحم','M6 1h12v22H6zM10 4v3h4V4zm0 6v3h4v-3zm0 6v3h4v-3z'],
    closed:['#EB3223','مغلق','M7 2h10l5 5v10l-5 5H7l-5-5V7zm-1 8v4h12v-4z']
  };
  const p=feature.properties;
  const [color,status,path]=Object.hasOwn(states,p.status)?states[p.status]:states.unknown;
  const title=p.name||'نقطة دون اسم · '+feature.id;
  const icon=L.divIcon({
    className:'darb-pin',iconSize:[42,42],iconAnchor:[21,21],popupAnchor:[0,-24],
    html:`<span style="display:grid;place-items:center;border:3px solid white;border-radius:50%;width:42px;height:42px;box-sizing:border-box;background:${color};box-shadow:0 0 0 5px ${color}24,0 3px 7px #0004"><svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path fill="white" fill-rule="evenodd" d="${path}"/></svg></span>`
  });
  const info=document.createElement('div');
  info.dir='rtl';
  const confidence={high:'عالية',medium:'متوسطة'};
  const rows=[title,'الخليل · '+p.source,'الحالة · '+(p.displayState||status)];
  if(p.status==='congested'&&Number.isFinite(p.previous_delay_s)){
    const change=p.delay_s-p.previous_delay_s;
    const amount=Math.abs(change).toLocaleString('ar-PS');
    rows.push(change===0?'التأخير ثابت':(change>0?'زاد التأخير ':'انخفض التأخير ')+amount+' ثانية عن الفترة السابقة');
  }
  if(p.confidence)rows.push('ثقة الموقع حسب درب · '+confidence[p.confidence]);
  for(const [index,row] of rows.entries()){
    const el=document.createElement(index?'div':'strong');
    el.textContent=row;
    info.append(el);
  }
  if(onEdit){
    const stamp=document.createElement('small');
    stamp.textContent='حالة تجريبية · '+p.updated;
    const next=document.createElement('small');
    next.style.display='block';
    next.textContent=p.refreshText||'';
    const action=document.createElement('button');
    action.className='gateAction';
    action.textContent='تعديل الحالة';
    action.onclick=onEdit;
    info.append(stamp,next,action);
  }
  return L.marker(L.GeoJSON.coordsToLatLng(feature.geometry.coordinates),{icon,title,alt:title}).bindPopup(info);
}
