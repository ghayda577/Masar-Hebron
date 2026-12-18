"""Municipal service trips and sector deliveries on the shared street graph."""
import json
import agents
import math
import time
from functools import lru_cache
import mobility as m

# Points along a connected demonstration corridor. Each sector owns its stop names.
SECTORS = {
    "healthcare": ("الصحة", "نقل إسعافي", "AMB-07", "ambulance", "#bf4d56", ["استقبال المستشفى"]),
    "water": ("المياه", "صيانة شبكة المياه", "WTR-02", "drop", "#2479a3", ["موقع تسرب الشبكة"]),
    "waste": ("النفايات", "جمع حاويات السوق", "WST-04", "truck", "#327762", ["حاوية السوق", "حاوية الحي", "محطة التفريغ"]),
    "education": ("التعليم", "خط الباص المدرسي", "BUS-03", "bus", "#a26716", ["موقف الصباح", "موقف الحي", "بوابة المدرسة"]),
    "agriculture": ("الزراعة", "نقل المحصول للسوق", "AGR-05", "leaf", "#657b38", ["مركز تجميع المحصول", "سوق الخضار"]),
    "emergency": ("الطوارئ", "وصول فريق الاستجابة", "RES-01", "shield", "#77549a", ["موقع البلاغ"]),
}


def point_node(point):
    if not isinstance(point,list) or len(point)!=2 or not all(type(x) in (float,int) and math.isfinite(x) for x in point):
        raise ValueError("اختر موقعًا صالحًا من الخريطة.")
    n = m.nearest(point)
    if math.hypot((m.NODES[n][0]-point[0])*111200,(m.NODES[n][1]-point[1])*94800)>180:
        raise ValueError("الموقع خارج شبكة شوارع التجربة. اختر نقطة أقرب إلى وسط الخليل.")
    return n


# Fictional work orders use distinct street vertices from the local OSM extract.
# Each visit has a site, a service duration in minutes and a workload description.
PROFILES = {
    "water": (24, "فان الصيانة", "431971248", [
        ("غرفة محابس الحي", "432079614", 14, "فحص صمام تغذية"),
        ("منهل شارع السوق", "432083717", 22, "إصلاح تسرب في وصلة توزيع")]),
    "waste": (20, "ضاغطة جمع", "1423042209", [
        ("حاويات سوق الخضار", "432170021", 5, "٣ حاويات"),
        ("نقطة الجمع الشمالية", "14255578413", 3, "حاويتان"),
        ("ساحة المحال", "432232714", 4, "٣ حاويات"),
        ("ساحة التفريغ", "431795729", 8, "تفريغ حمولة الجولة")]),
    "education": (22, "حافلة مدرسية", "12517914571", [
        ("موقف المكتبة", "4191951407", 2, "صعود ٨ طلاب"),
        ("موقف الحديقة", "12521540345", 2, "صعود ٦ طلاب"),
        ("موقف الحي الغربي", "432079614", 3, "صعود ١٠ طلاب"),
        ("بوابة المدرسة", "12520414650", 4, "نزول الطلاب")]),
    "agriculture": (23, "شاحنة تبريد", "431795729", [
        ("مركز فرز المحصول", "432079614", 12, "تحميل ١٨ صندوقًا"),
        ("رصيف السوق", "432170021", 8, "تسليم المحصول")]),
    "emergency": (28, "مركبة استجابة", "431924817", [
        ("نقطة استقبال البلاغ", "432232714", 5, "تقييم بلاغ تجريبي")]),
    "healthcare": (25.2, "سيارة إسعاف", m.START, [
        ("استقبال المستشفى", m.DESTS["A"], 6, "تسليم الحالة")]),
}
DEFAULT_SERVICE = {"water": 12, "waste": 4, "education": 2, "agriculture": 8, "healthcare": 6, "emergency": 5}


def seed(sector, reports):
    _, _, origin, visits = PROFILES[sector]
    stops = [dict(name=name, node=node, service=minutes*60, work=work)
             for name,node,minutes,work in visits]
    return dict(origin=origin, stops=stops, finished=[], version=1, model=2,
                updated=m.moment().isoformat())


def next_stops(sector, shared):
    if sector=="healthcare":
        return [dict(name=shared["hospitals"][shared["destination"]],node=m.DESTS[shared["destination"]])]
    return seed(sector,{})["stops"]


def plan(origin, stops, reports, optimize, sector="healthcare"):
    """Shortest directed legs; exact subset DP with a fixed final destination."""
    from functools import lru_cache
    vertices = [s["node"] for s in stops] + [origin]
    start = len(stops)
    speed = PROFILES[sector][0]

    @lru_cache(maxsize=None)
    def leg(a, b):
        return m.route(vertices[a], vertices[b], reports, speed)

    @lru_cache(maxsize=None)
    def remaining(a, mask):
        if not mask:
            last = len(stops)-1
            final = leg(a, last)
            return (final["cost_seconds"], (last,)) if final else (math.inf, ())
        best = (math.inf, ())
        for b in range(len(stops)-1):
            if mask & (1 << b):
                part = leg(a,b)
                if part is None:
                    continue
                tail, order = remaining(b,mask ^ (1 << b))
                candidate = part["cost_seconds"] + tail
                if candidate < best[0]:
                    best = candidate, (b,) + order
        return best

    order = range(len(stops))
    if optimize and len(stops)>1:
        mask = (1 << (len(stops)-1))-1
        held = next((i for i,s in enumerate(stops) if s.get("in_service")),None)
        if held is None:
            cost, order = remaining(start,mask)
        else:
            cost, tail = remaining(held,mask ^ (1 << held))
            order = (held,)+tail
        if not math.isfinite(cost):
            return None
    line, visits, meters, driving, servicing = [], [], 0, 0.0, 0
    a = start
    timeline = []
    for b in order:
        part = leg(a,b)
        if part is None:
            return None
        stop = stops[b]
        clock = driving + servicing
        for left,right,road,dt in zip(part.get("nodes",[]),part.get("nodes",[])[1:],part.get("roads",[]),part.get("times",[])):
            timeline.append(dict(start=clock,end=clock+dt,a=left,b=right,road=road,name=m.NAMES.get(road) or "شارع فرعي",
                                 p=m.coordinate(left),q=m.coordinate(right)))
            clock += dt
        line.extend(part["coordinates"][1:] if line else part["coordinates"])
        meters += part["meters"]
        driving += part["cost_seconds"]
        dwell = stop.get("service",DEFAULT_SERVICE[sector]*60)
        timeline.append(dict(start=driving+servicing,end=driving+servicing+dwell,a=stop["node"],b=stop["node"],
                             p=m.NODES[stop["node"]],q=m.NODES[stop["node"]],visit=b))
        visits.append(dict(name=stop["name"],point=m.NODES[stop["node"]],eta=round(driving+servicing),
                           service=dwell,work=stop.get("work","خدمة ميدانية"),leg_seconds=part["seconds"]))
        servicing += dwell
        a = b
    return dict(coordinates=line,meters=meters,seconds=round(driving+servicing),stops=visits,
                arrival_seconds=visits[-1]["eta"] if visits else 0, drive_seconds=round(driving),service_seconds=servicing,
                timeline=timeline)


RATE = 12


@lru_cache(maxsize=128)
def leg_options(origin,destination,speed,report_json):
    reports=json.loads(report_json)
    primary=m.route(origin,destination,reports,speed)
    if not primary:
        return []
    choices=[primary]
    seen={tuple(primary["nodes"])}
    edges=list(zip(primary["nodes"],primary["nodes"][1:]))
    # Try central edges first to find visibly different feasible itineraries.
    # Sample several places along a leg and bound optional detours only.
    samples=min(6,len(edges))
    for i in sorted(range(samples),key=lambda i:abs(i-samples/2)):
        a,b=edges[i*len(edges)//samples]
        other=m.route(origin,destination,reports,speed,excluded={(a,b)},
                      max_cost=primary["cost_seconds"]*1.6+90)
        if other and tuple(other["nodes"]) not in seen:
            choices.append(other)
            seen.add(tuple(other["nodes"]))
            if len(choices)==3:
                break
    return choices


def compare_routes(origin,trip,base,reports,speed):
    if not trip or not trip["stops"]:
        return [],[]
    closed=sorted({reports[e["road"]]["name"] for e in (base or {}).get("timeline",[])
                   if e.get("road") in reports and m.is_closed(reports[e["road"]],e["a"],e["b"])})
    report_json=json.dumps(reports,sort_keys=True)
    legs=[]
    for destination in (e["a"] for e in trip["timeline"] if "visit" in e):
        choices=leg_options(origin,destination,speed,report_json)
        if not choices:
            return [],closed
        legs.append(choices)
        origin=destination
    candidates=[]
    for i,choices in enumerate(legs):
        for alt in choices[1:]:
            parts=[part[0] for part in legs]
            parts[i]=alt
            geometry=[]
            for part in parts:
                geometry.extend(part["coordinates"][1:] if geometry else part["coordinates"])
            candidates.append(dict(coordinates=geometry,seconds=round(sum(p["cost_seconds"] for p in parts)),
                                   meters=sum(p["meters"] for p in parts)))
    candidates.sort(key=lambda c:c["seconds"])
    return candidates[:2],closed


def position(job, now):
    motion = job["motion"]
    elapsed = max(0,(now-motion["since"])*RATE)
    completed = []
    origin = job["origin"]
    for event in motion["timeline"]:
        if elapsed < event["end"]:
            if "visit" in event:
                return origin,completed,(event["visit"],event["end"]-elapsed)
            fraction = (elapsed-event["start"])/(event["end"]-event["start"])
            return m.between(event["a"],event["b"],event["road"],fraction),completed,None
        origin = event["b"]
        if "visit" in event:
            completed.append(event["visit"])
    return origin,completed,None


def access(db, action=None, body=None, shared=None):
    body = body or {}
    sector = str(body.get("sector",""))
    if action and sector not in SECTORS:
        raise ValueError("القطاع غير معروف.")
    if sector=="healthcare" and action=="move":
        existing = db.execute("SELECT name FROM sqlite_master WHERE name='mobility'").fetchone()
        row = db.execute("SELECT body FROM mobility WHERE id=1").fetchone() if existing else None
        dest = json.loads(row[0])["destination"] if row else "A"
        shared = m.access(db,"emergency",dict(point=body.get("point"),destination=dest))
    elif shared is None:
        shared = m.access(db)
    reports=shared["routing_reports"]
    info=shared["agents"]
    bus=agents.Network(db,info["clock"],{r["id"]:r for r in shared["reports"]},shared["revision"])
    bus.correlation=info["correlation"]
    bus.trace=info["trace"]
    bus.inputs={"effective":reports}
    now = time.time()
    db.execute("CREATE TABLE IF NOT EXISTS fleet_jobs(sector TEXT PRIMARY KEY, body TEXT)")
    db.execute("CREATE TABLE IF NOT EXISTS fleet_receipts(sector TEXT, version TEXT, stamp TEXT, body TEXT, PRIMARY KEY(sector,version))")
    jobs = []
    for key,(name,title,vehicle,icon,color,labels) in SECTORS.items():
        row = db.execute("SELECT body FROM fleet_jobs WHERE sector=?",(key,)).fetchone()
        job = json.loads(row[0]) if row else seed(key,reports)
        migrating = row and job.get("model") != 2
        if migrating:
            previous = job["version"]
            if previous == 1 and not job["finished"]:
                job = seed(key,reports)
            job.update(model=2,version=previous+1,updated=m.moment().isoformat())
        if key=="healthcare" and not job.get("managed"):
            job["origin"]=m.nearest(shared["ambulance"])
            job["stops"]=[dict(name=shared["healthcare"]["destination"],node=m.DESTS[shared["destination"]])]
        motion = job.get("motion")
        running = motion is not None
        if running and key==sector and action not in (None,"start","clear"):
            raise ValueError("الجولة قيد التشغيل. يمكن تعديل حالة الطريق من الخريطة.")
        reason = "تحديث الخطة"
        changed = False
        replan = running and motion["revision"] != shared["revision"]
        current = job["origin"]
        if running:
            current,completed,service = position(job,now)
            ended = bool(job["stops"]) and len(completed)==len(job["stops"])
            if replan or ended:
                job["origin"]=current
                if service:
                    i,left=service
                    job["stops"][i].update(service=left,in_service=True)
                job["finished"].extend(job["stops"][i]["name"] for i in completed)
                job["stops"]=[s for i,s in enumerate(job["stops"]) if i not in completed]
                job["version"]+=1
                job["updated"]=m.moment().isoformat()
                changed=True
                reason="إعادة توجيه من موقع المركبة" if not ended else "اكتملت الجولة"
                if ended:
                    running=False
                    job.pop("motion")
        if key==sector and action and not (action=="start" and running):
            if action=="clear":
                job.pop("motion",None)
                job.update(origin=current,stops=[],managed=True)
                running=False
                reason="إنهاء الجولة ومسح المسارات"
            elif action=="start":
                if not job["stops"]:
                    raise ValueError("ابدأ جولة جديدة أولًا.")
                running=True
                current=job["origin"]
                job["managed"]=True
                reason="بدأت الجولة"
            elif action=="move":
                if not job["stops"]:
                    job["stops"]=next_stops(key,shared)
                    job["finished"]=[]
                point=body.get("point")
                point_node(point)
                job["origin"]=m.pickup_node(point,job["stops"][0]["node"])
                current=job["origin"]
                if key=="healthcare": job.pop("managed",None)
            elif action=="stop" and key!="healthcare":
                label=body.get("name")
                if not isinstance(label,str) or not label.strip() or len(label)>60 or len(job["stops"])>=12:
                    raise ValueError("أدخل اسمًا من ١ إلى ٦٠ حرفًا. الحد الأقصى ١٢ محطة.")
                stop=dict(name=label.strip(),node=point_node(body.get("point")))
                job["stops"].insert(max(0,len(job["stops"])-1),stop)
            elif action=="arrive" and key!="healthcare":
                suggested=plan(job["origin"],job["stops"],reports,key=="waste",key)
                if not suggested or not suggested["stops"]:
                    raise ValueError("لا توجد محطة متاحة للتأكيد.")
                if body.get("version")!=f'{job["version"]}.{shared["revision"]}':
                    raise ValueError("تغيّر المسار. حدّث الصفحة وراجع المحطة التالية.")
                first=suggested["stops"][0]
                stop=next(s for s in job["stops"] if s["name"]==first["name"] and m.NODES[s["node"]]==first["point"])
                job["stops"].remove(stop)
                job["finished"].append(stop["name"])
                job["origin"]=stop["node"]
            elif action=="reset":
                version=job["version"]
                job=seed(key,reports)
                job["version"]=version
                current=job["origin"]
                if key=="healthcare":
                    job["origin"]=current=m.nearest(shared["ambulance"])
                    job["stops"]=[dict(name=shared["healthcare"]["destination"],node=m.DESTS[shared["destination"]])]
            else:
                raise ValueError("العملية غير متاحة لهذه المهمة.")
            job["version"]+=1
            job["updated"]=m.moment().isoformat()
            changed=True
        best=bus.ask(key,"T5","dispatch.plan",dict(origin=job["origin"],stops=job["stops"],sector=key))
        base=plan(job["origin"],job["stops"],{},False,key)
        status="done" if not job["stops"] else "ready" if best else "blocked"
        if running and (not motion or replan):
            if not best and not motion:
                raise ValueError("تعذّر تشغيل الجولة لعدم وجود مسار سالك.")
            job["motion"]=dict(since=now,revision=shared["revision"],timeline=best["timeline"] if best else [])
            job["notice"]=reason if best else "توقفت المركبة لعدم وجود مسار سالك"
        if not row or migrating or changed:
            db.execute("INSERT OR REPLACE INTO fleet_jobs VALUES (?,?)",(key,json.dumps(job)))
        version=f'{job["version"]}.{shared["revision"]}'
        stamp=max(job["updated"],shared["updated"])
        result=dict(sector=key,name=name,title=title,vehicle=vehicle,icon=icon,color=color,origin=m.coordinate(current if running else job["origin"]),
                    playback=dict(since=job["motion"]["since"],rate=RATE,now=now,notice=job.get("notice")) if running else None,
                    best=best,base=base,version=version,status=status,updated=stamp,finished=job["finished"],
                    vehicle_type=PROFILES[key][1],speed_kmh=PROFILES[key][0],
                    stops=[dict(name=s["name"],point=m.NODES[s["node"]]) for s in job["stops"]])
        def crossings(path):
            found=set()
            for edge in (path or {}).get("timeline",[]):
                gate=reports.get(edge.get("road"),{}).get("checkpoint")
                if gate and m.crosses_point(edge["a"],edge["b"],gate["edge"],gate["fraction"]):
                    found.add(gate["id"])
            return found

        used=crossings(best)
        relevant=used | crossings(base)
        result["checkpoints"]=[dict(id=g["id"],name=g["name"],state=g["state"],delay_s=g["delay_s"],used=g["id"] in used)
                               for g in shared["reports"] if g["id"] in relevant]
        jobs.append(result)
        result["alternatives"],result["closed_on_baseline"]=compare_routes(
            job["origin"],best,base,reports,PROFILES[key][0])
        receipt=dict(sector=key,name=name,title=title,vehicle=vehicle,status=status,version=version,updated=stamp,
                     eta=best["arrival_seconds"] if best else None,stops=len(job["stops"]),route=best,simulated=True,
                     position=result["origin"],reason=reason)
        route_roads=dict.fromkeys(e["road"] for e in (best or {}).get("timeline",[]) if "road" in e)
        receipt.update(checkpoints=result["checkpoints"],forecast_time=bus.valid_until,forecast_roads=[
            dict(id=r,name=info["streets"][r]["name"],level=info["forecast"][r]["forecast"])
            for r in route_roads if r in info["forecast"]],correlation_id=bus.correlation,road_state_version=shared["revision"],
                       route_id=f"{vehicle}-{version}",valid_until=bus.valid_until)
        bus.handlers["T5"].handle(bus,"dispatch.deliver",receipt)
        if key=="waste":
            bus.ask("waste","T5","waste.fleet.summary",dict(object_id=vehicle,sequence=job["version"],
                    status=status,observed_at=stamp,route_id=receipt["route_id"]))
    messages=[]
    for (raw,) in db.execute("SELECT body FROM fleet_receipts ORDER BY stamp DESC,rowid DESC LIMIT 60"):
        record=json.loads(raw)
        record.pop("route")
        messages.append(record)
    return dict(jobs=jobs,agents=info,reports=shared["reports"],messages=messages,hospitals=shared["hospitals"],destination=shared["destination"])

