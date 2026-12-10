"""Routing on a local OSM street graph using fictional road reports."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import heapq
import json
import math
from pathlib import Path

CITY = json.loads((Path(__file__).parent / "data/streets.json").read_text(encoding="utf8"))
NODES = CITY["nodes"]
GRAPH = defaultdict(list)
NAMES = {}
for road, name, vertices, one_way in CITY["roads"]:
    NAMES[road] = name
    for a, b in zip(vertices, vertices[1:]):
        p, q = NODES[a], NODES[b]
        meters = math.hypot((p[0]-q[0])*111200, (p[1]-q[1])*94800)
        GRAPH[a].append((b, road, meters))
        if not one_way:
            GRAPH[b].append((a, road, meters))


def nearest(point, candidates=NODES):
    return min(candidates, key=lambda n: ((NODES[n][0]-point[0])*1.17)**2+(NODES[n][1]-point[1])**2)


def pickup_node(point, destination):
    """Snap a mock pickup to a nearby street connected to its service destination."""
    reverse=defaultdict(list)
    for a,edges in GRAPH.items():
        for b,_,_ in edges:
            reverse[b].append(a)
    seen={destination}
    stack=[destination]
    while stack:
        for a in reverse[stack.pop()]:
            if a not in seen:
                stack.append(a)
                seen.add(a)
    n=nearest(point,seen)
    if math.hypot((NODES[n][0]-point[0])*111200,(NODES[n][1]-point[1])*94800)>180:
        raise ValueError("اختر موقعًا أقرب إلى شارع متصل بمحطة القطاع ضمن شبكة وسط الخليل.")
    return n


def coordinate(node):
    if ":" not in node:
        return NODES[node]
    a,b,_,fraction = node.split(":")
    return [u+(v-u)*float(fraction) for u,v in zip(NODES[a],NODES[b])]


def between(a,b,road,fraction):
    if fraction <= 0: return a
    if fraction >= 1: return b
    if ":" in a:
        left,right,_,old = a.split(":")
        target = 1 if b == right else 0
        fraction = float(old)+(target-float(old))*fraction
        a,b = left,right
    return f"{a}:{b}:{road}:{fraction:.12f}"


def exits(node):
    if ":" not in node:
        return GRAPH[node]
    a,b,road,fraction = node.split(":")
    result = []
    for src,dst,portion in [(a,b,1-float(fraction)),(b,a,float(fraction))]:
        for target,r,meters in GRAPH[src]:
            if target==dst and r==road:
                result.append((dst,r,meters*portion))
    return result


def crosses_point(a,b,edge):
    if not edge:
        return False
    if ":" not in a:
        return {a,b}==set(edge)
    left,right,_,fraction=a.split(":")
    if {left,right}!=set(edge):
        return False
    return float(fraction)<=0.5 if b==right else float(fraction)>=0.5


def is_closed(report,a,b):
    return report.get("state")=="closed" and (report.get("scope")!="point" or crosses_point(a,b,report.get("edge")))


def route(start, end, reports, speed_kmh=25.2, excluded=()):
    queue = [(0, start)]
    costs = {start: 0}
    prev = {}
    while queue:
        cost, a = heapq.heappop(queue)
        if cost != costs[a]:
            continue
        if a == end:
            break
        for b, road, meters in exits(a):
            report = reports.get(road, {})
            if is_closed(report,a,b) or (a,b) in excluded or (b,a) in excluded:
                continue
            factor = {"clear": 1, "busy": 2.8, "heavy": 5}[report.get("traffic", "clear")]
            if not report.get("forecast_expired"):
                factor += {"clear": 0, "busy": .6, "heavy": 1.4}[report.get("forecast", "clear")]
            seconds = meters * 3.6 / speed_kmh * factor
            if crosses_point(a,b,report.get("edge")):
                seconds += 60 * (3 if report["state"] == "slow" else 0)
            if cost + seconds < costs.get(b, math.inf):
                costs[b] = cost + seconds
                prev[b] = (a, road, meters)
                heapq.heappush(queue, (costs[b], b))
    if end not in costs:
        return None
    path, roads, distance = [end], [], 0
    while path[-1] != start:
        a, road, meters = prev[path[-1]]
        roads.append(road)
        distance += meters
        path.append(a)
    path.reverse()
    return {"nodes":path, "roads":roads[::-1], "coordinates":[coordinate(n) for n in path],
            "times":[costs[b]-costs[a] for a,b in zip(path,path[1:])],
            "seconds":round(costs[end]), "cost_seconds":costs[end], "meters":round(distance)}


START = nearest([31.539, 35.095])
def reachable(start):
    visited, stack = {start}, [start]
    while stack:
        for other, _, _ in GRAPH[stack.pop()]:
            if other not in visited:
                visited.add(other)
                stack.append(other)
    return visited


SERVICE_AREA = reachable(START)
DESTS = {"A": nearest([31.5308, 35.100], SERVICE_AREA), "B": nearest([31.534, 35.104], SERVICE_AREA)}
LABELS = {"A":"مستشفى المدينة التجريبي","B":"مركز الشفاء التجريبي"}


def moment():
    return datetime.now(timezone.utc).replace(microsecond=0)


def seed():
    now = moment()
    initial = route(START, DESTS["A"], {})
    reports = {}
    # Use a closable street with a connected detour for the opening demonstration.
    for road in initial["roads"][len(initial["roads"])//3:]:
        detour = route(START, DESTS["A"], {road:{"state":"closed"}})
        if detour and detour["meters"] > initial["meters"]+30:
            break
    def post(road_id, name, state, traffic, forecast, mins, path):
        i = path["roads"].index(road_id)
        edge = path["nodes"][i:i+2]
        p,q = (NODES[n] for n in edge)
        reports[road_id] = dict(id=road_id,name=name,state=state,traffic=traffic,
            forecast=forecast,edge=edge,point=[(p[0]+q[0])/2,(p[1]+q[1])/2],
            updated=(now-timedelta(minutes=mins)).isoformat(),source="بلاغ ميداني تجريبي")
    post(road,"نقطة السرو","closed","heavy","busy",4,initial)
    for path,name,state,traffic,forecast,mins in [
        (detour,"نقطة الياسمين","open","clear","clear",2),
        (initial,"نقطة الزيتون","slow","busy","heavy",7)]:
        rid = next(r for r in reversed(path["roads"]) if r not in reports)
        post(rid,name,state,traffic,forecast,mins,path)
    return {"start":START,"destination":"A","reports":reports,"revision":1,"updated":now.isoformat()}


def snapshot(state):
    start, end = state["start"], DESTS[state["destination"]]
    reference = route(start,end,{})
    best = route(start,end,state["reports"])
    base_closed = bool(reference and any(is_closed(state["reports"].get(r,{}),a,b)
                          for a,b,r in zip(reference["nodes"],reference["nodes"][1:],reference["roads"])))
    def public(path):
        if path is None:
            return None
        return {k:path[k] for k in ("coordinates","meters","seconds")}
    return {"simulated":True,"revision":state["revision"],"updated":state["updated"],
            "ambulance":NODES[start],"hospital":NODES[end],"destination":state["destination"],
            "hospitals":LABELS,"reports":list(state["reports"].values()),
            "baseline":public(reference),"baseline_closed":base_closed,"recommended":public(best),
            "healthcare":{"source":"emergency","recipient":"healthcare","vehicle":"AMB-07",
                "destination":LABELS[state["destination"]],"status":"route_ready" if best else "no_route",
                "eta_seconds":best["seconds"] if best else None,"ambulance":NODES[start],
                "recommended":public(best),"revision":state["revision"],"received_at":state["updated"]}}


def access(db, action=None, body=None):
    db.execute("BEGIN IMMEDIATE")
    db.execute("CREATE TABLE IF NOT EXISTS mobility (id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
    row = db.execute("SELECT body FROM mobility WHERE id=1").fetchone()
    state = json.loads(row[0]) if row else seed()
    for report in state["reports"].values():
        report.setdefault("scope","point" if report["name"] in ("نقطة السرو","نقطة الزيتون","نقطة الياسمين") else "road")
    if action == "emergency":
        point = body.get("point")
        if not isinstance(point,list) or len(point)!=2 or any(type(x) not in (float,int) or not math.isfinite(x) for x in point):
            raise ValueError("حدّد إحداثيات سيارة الإسعاف على الخريطة.")
        n = nearest(point)
        if math.hypot((NODES[n][0]-point[0])*111200,(NODES[n][1]-point[1])*94800)>180:
            raise ValueError("اختر شارعًا ضمن شبكة التجربة في وسط الخليل.")
        if body.get("destination") not in LABELS:
            raise ValueError("اختر مستشفى من القائمة.")
        state.update(start=pickup_node(point,DESTS[body["destination"]]),destination=body["destination"])
    elif action == "report":
        report = state["reports"].get(str(body.get("id")))
        if report is None and body.get("state")=="closed":
            road=str(body.get("id"))
            edge=body.get("edge")
            if isinstance(edge,list) and len(edge)==2 and all(isinstance(n,str) and n in NODES for n in edge):
                a,b=edge
                if any(node==b and way==road for node,way,_ in GRAPH[a]):
                    report=dict(id=road,name=NAMES.get(road) or f"مقطع {road}",edge=edge,
                                point=[(u+v)/2 for u,v in zip(NODES[a],NODES[b])],source="إغلاق تجريبي")
                    state["reports"][road]=report
        if not report or body.get("state") not in ("open","slow","closed") or any(body.get(k) not in ("clear","busy","heavy") for k in ("traffic","forecast")):
            raise ValueError("تحقّق من بيانات تحديث الطريق.")
        report.update({k:body[k] for k in ("state","traffic","forecast")})
        if body.get("edge"):
            report["scope"]="road"
        report["updated"] = moment().isoformat()
    expired_now = False
    for report in state["reports"].values():
        until = datetime.fromisoformat(report["updated"]) + timedelta(minutes=30)
        expired = moment() >= until
        expired_now |= expired != report.get("forecast_expired", False)
        report["forecast_expired"] = expired
    if action or expired_now:
        state["updated"] = moment().isoformat()
        state["revision"] += 1
    view = snapshot(state)
    db.execute("CREATE TABLE IF NOT EXISTS healthcare_inbox (revision INTEGER PRIMARY KEY, message TEXT NOT NULL)")
    if action or expired_now or not row:
        db.execute("INSERT OR REPLACE INTO mobility VALUES (1,?)",(json.dumps(state),))
    receipt = view["healthcare"]
    receipt.update(simulated=True, baseline=view["baseline"], baseline_closed=view["baseline_closed"],
                   hospital=view["hospital"])
    db.execute("INSERT OR IGNORE INTO healthcare_inbox VALUES (?,?)",
               (state["revision"], json.dumps(receipt)))
    view["healthcare"] = json.loads(db.execute(
        "SELECT message FROM healthcare_inbox WHERE revision=?", (state["revision"],)
    ).fetchone()[0])
    return view

