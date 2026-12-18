"""Routing on a local OSM street graph using fictional road reports."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import agents
import checkpoints
import heapq
import json
import math
from pathlib import Path

CITY = json.loads((Path(__file__).parent / "data/streets.json").read_text(encoding="utf8"))
NODES = CITY["nodes"]
GRAPH = defaultdict(list)
NAMES = {}
FORECAST_STREETS = {}
for road, name, vertices, one_way in CITY["roads"]:
    NAMES[road] = name
    if road in agents.HISTORY["road_zones"]:
        segment = FORECAST_STREETS.setdefault(road, dict(name=name or "مقطع "+road, lines=[]))
        segment["lines"].append([NODES[node] for node in vertices])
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


def crosses_point(a,b,edge,position=0.5):
    if not edge:
        return False
    if ":" not in a:
        return {a,b}==set(edge)
    left,right,_,fraction=a.split(":")
    if {left,right}!=set(edge):
        return False
    if left!=edge[0]:
        position=1-position
    return float(fraction)<=position if b==right else float(fraction)>=position


def is_closed(report,a,b):
    if report.get("state")=="closed":
        return True
    gate=report.get("checkpoint")
    return bool(gate and gate["state"]=="closed" and crosses_point(a,b,gate["edge"],gate["fraction"]))


def route(start, end, reports, speed_kmh=25.2, excluded=(), max_cost=math.inf):
    queue = [(0, 0, start)]
    target=coordinate(end)
    costs = {start: 0}
    prev = {}
    while queue:
        estimate, cost, a = heapq.heappop(queue)
        if estimate>max_cost:
            return None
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
            gate=report.get("checkpoint")
            if gate and gate["state"]=="slow" and crosses_point(a,b,gate["edge"],gate["fraction"]):
                seconds += gate["delay_s"]
            if cost + seconds < costs.get(b, math.inf):
                costs[b] = cost + seconds
                prev[b] = (a, road, meters)
                point=NODES[b]
                straight=math.hypot((point[0]-target[0])*111200,(point[1]-target[1])*94800)
                heapq.heappush(queue, (costs[b]+straight*3.6/speed_kmh, costs[b], b))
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


def checkpoint_now():
    return datetime.now(timezone.utc)


def checkpoint_reports():
    features=json.loads((Path(__file__).parent/"web/Darb-Hebron/hebron.geojson").read_bytes())["features"]
    bindings=json.loads((Path(__file__).parent/"data/checkpoint_edges.json").read_bytes())
    reports={}
    for feature in features:
        key=feature["id"]
        link=bindings[key]
        props=feature["properties"]
        state=link["state"]
        reports[key]=dict(link,id=key,point=feature["geometry"]["coordinates"][::-1],
            name=props["name"] or "نقطة غير مسمّاة",scope="checkpoint",traffic="busy" if state=="slow" else "clear",
            confidence=props["confidence"],source=props["source"],updated=moment().isoformat())
    return reports


def seed():
    return dict(start=START,destination="A",reports=checkpoint_reports(),revision=1,updated=moment().isoformat())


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
    if state.get("agent_model")!=3:
        retained={key:r for key,r in state["reports"].items()
                  if r.get("scope")!="point" and r["name"] not in ("نقطة السرو","نقطة الزيتون","نقطة الياسمين")}
        state["reports"]={**checkpoint_reports(),**retained}
    now=checkpoint_now()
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
    clock=state.setdefault("clock",{"day":0,"slot":16})
    if action=="clock":
        day,slot=body.get("day"),body.get("slot")
        if type(day) is not int or type(slot) is not int or not 0<=day<7 or not 0<=slot<48:
            raise ValueError("اختر يومًا وفترة صحيحة للمحاكاة.")
        clock.update(day=day,slot=slot)
    bus=agents.Network(db,clock,state["reports"],state["revision"])
    expired=bus.ask("T5","T2","road.expire",{})
    for report in expired:
        state["reports"][report["id"]]=report
    if action=="report":
        report=bus.ask("sector","T2","road.review",body)
        if report.get("scope")=="checkpoint":
            delay=body.get("delay_s",240) if report["state"]=="slow" else 0
            if report["state"]=="slow" and (type(delay) is not int or not 240<=delay<=1200):
                raise ValueError("اختر تأخيرًا بين ٤ و٢٠ دقيقة.")
            report.update(checkpoints.manual(now,delay),context=[clock["day"],clock["slot"]])
        state["reports"][report["id"]]=report
    inputs=bus.ask("T5","T4","road.inputs",dict(now=now))
    touched,changed,events=inputs.pop("refresh")
    migrate=state.get("agent_model")!=3
    if action or migrate or expired or changed:
        state["updated"]=moment().isoformat()
        state["revision"]+=1
        state["agent_model"]=3
    bus.revision=state["revision"]
    if action or migrate or expired or changed:
        changes=list(expired)+events
        if action=="report":
            changes.append(state["reports"][str(body["id"])])
        bus.publish_inputs(inputs,changes)
    view=snapshot(dict(state,reports=inputs["effective"]))
    view["reports"]=[dict(r,forecast=inputs["effective"].get(r.get("road",rid),{}).get("forecast"),forecast_expired=False)
                     for rid,r in state["reports"].items()]
    view["agents"]=dict(clock=clock,timestamp=bus.timestamp,streets=FORECAST_STREETS,forecast=inputs["forecast"],
                        observed=inputs["observed"],trace=bus.trace,correlation=bus.correlation,
                        wires={k:"transportation."+v for k,v in agents.WIRES.items()})
    view["routing_reports"]=inputs["effective"]
    db.execute("CREATE TABLE IF NOT EXISTS healthcare_inbox (revision INTEGER PRIMARY KEY, message TEXT NOT NULL)")
    if action or migrate or not row or expired or touched or changed:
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

