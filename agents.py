"""Local transportation agents. Messages are delivered synchronously within one DB transaction."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from uuid import uuid4

HISTORY = json.loads((Path(__file__).parent / "data/traffic_history.json").read_text(encoding="utf8"))
WIRES = dict(T1="traffic-monitoring", T2="road-status", T3="traffic-prediction",
             T4="route-optimization", T5="transportation-coordination")
ZONES = {"school":"المدارس","work":"أماكن العمل","mixed":"المدارس وأماكن العمل","market":"الأسواق"}


def level(percent):
    if percent >= 65:
        return "heavy"
    return "busy" if percent >= 40 else "clear"


class Monitor:
    def handle(self, bus, kind, payload):
        clock = bus.clock
        # Synthetic sensor snapshot for the selected half-hour, including missing readings.
        readings = {}
        for index,(road,zone) in enumerate(HISTORY["road_zones"].items()):
            value = HISTORY["weeks"][zone][-1][clock["day"]][clock["slot"]]
            if index % 7 == 6:
                value = None
            readings[road] = dict(percent=value,traffic=level(value) if value is not None else None,
                                  observed_at=bus.timestamp,missing=value is None)
        return readings


class Roads:
    def handle(self,bus,kind,payload):
        if kind=="checkpoint.refresh":
            import checkpoints
            return checkpoints.refresh(bus.roads,payload["now"],bus.clock,payload["load"])
        if kind=="road.snapshot":
            return bus.roads
        if kind=="road.expire":
            now=datetime.now(timezone.utc)
            expired=[]
            for road,report in bus.roads.items():
                if report.get("state")=="closed" and report.get("effective_until") and datetime.fromisoformat(report["effective_until"])<=now:
                    expired.append(self.handle(bus,"road.review",dict(id=road,state="open",traffic=report["traffic"])))
            return expired
        import mobility as m
        road=str(payload.get("id",""))
        state=payload.get("state")
        checkpoint=bus.roads.get(road,{}).get("scope")=="checkpoint"
        if checkpoint and payload.get("edge") is not None:
            raise ValueError("لا يمكن تغيير موقع النقطة من بلاغ طريق.")
        if (not checkpoint and road not in m.NAMES) or state not in ("open","slow","closed") or payload.get("traffic") not in ("clear","busy","heavy"):
            raise ValueError("رفض T2 البلاغ: معرّف الطريق أو حالة الطريق أو القراءة غير صالحة.")
        existing=bus.roads.get(road)
        edge=payload.get("edge")
        if edge is not None:
            if not isinstance(edge,list) or len(edge)!=2 or not all(isinstance(x,str) and x in m.NODES for x in edge):
                raise ValueError("رفض T2 البلاغ لعدم صحة إحداثيات المقطع.")
            a,b=edge
            if not any(node==b and way==road for node,way,_ in m.GRAPH[a]):
                raise ValueError("رفض T2 البلاغ لأن المقطع لا ينتمي للطريق.")
        if not existing and (not edge or state!="closed"):
            raise ValueError("رفض T2 البلاغ: يلزم مقطع معروف لفتح سجل طريق جديد.")
        report=dict(existing or {})
        until=payload.get("effective_until")
        if until is not None:
            try:
                end=datetime.fromisoformat(until)
                if end.tzinfo is None or end<=datetime.now(timezone.utc):
                    raise ValueError()
            except (TypeError, ValueError):
                raise ValueError("رفض T2 البلاغ: نهاية الإغلاق يجب أن تكون وقتًا مستقبليًا محدد المنطقة الزمنية.")
        report["effective_until"]=until if state=="closed" else None
        if edge:
            report.update(edge=edge,point=[(x+y)/2 for x,y in zip(m.NODES[a],m.NODES[b])],scope="road")
        report.update(id=road,name=report.get("name") or m.NAMES[road] or "شارع فرعي",
                      source=report.get("source","إغلاق تجريبي"),state=state,traffic=payload["traffic"],
                      approval_ref="T2-"+uuid4().hex[:10],road_state_version=bus.revision+1,
                      updated=m.moment().isoformat())
        if checkpoint:
            report["traffic"]="busy" if state=="slow" else "clear"
        return report


class Predictor:
    def handle(self,bus,kind,observed):
        step=bus.clock["slot"]+1
        day=(bus.clock["day"]+step//48)%7
        slot=step%48
        forecasts={}
        for road,zone in HISTORY["road_zones"].items():
            samples=[week[day][slot] for week in HISTORY["weeks"][zone]]
            historical=median(samples)
            current=observed[road]["percent"]
            estimate=round(historical if current is None else .85*historical+.15*current)
            forecasts[road]=dict(zone=zone,percent=estimate,forecast=level(estimate),
                samples=len(samples),horizon_minutes=30,missing_reading=current is None,
                reason=("حركة مرتفعة" if estimate>=65 else "حركة متوسطة" if estimate>=40 else "حركة خفيفة")
                       +" حول "+ZONES[zone]+" حسب نمط الإشغال التجريبي لنفس اليوم والفترة",
                valid_until=(datetime.fromisoformat(bus.timestamp)+timedelta(minutes=30)).isoformat())
        return forecasts


class Optimizer:
    def handle(self,bus,kind,request):
        if kind=="road.inputs":
            observations=bus.ask("T4","T1","traffic.observed",{})
            forecast=bus.ask("T4","T3","traffic.forecast",observations)
            # Use the same observed and predicted demand as the street layer.
            available=[r["percent"] for r in observations.values() if not r["missing"]]
            predicted=[r["percent"] for r in forecast.values()]
            demand=available+predicted
            load=sum(demand)/(100*len(demand)) if demand else .45
            refresh=bus.ask("T4","T2","checkpoint.refresh",dict(now=request["now"],load=load))
            approved=bus.ask("T4","T2","road.snapshot",{})
            effective={road:dict(r) for road,r in approved.items() if r.get("scope")!="checkpoint"}
            for gate in approved.values():
                if gate.get("scope")=="checkpoint":
                    entry=effective.setdefault(gate["road"],{})
                    entry["checkpoint"]=gate
                    entry.setdefault("name",gate["name"])
            for road,entry in forecast.items():
                data=effective.setdefault(road,{})
                if observations[road]["traffic"] is not None:
                    data.setdefault("traffic",observations[road]["traffic"])
                data.update(forecast=entry["forecast"],forecast_expired=False)
            return dict(effective=effective,observed=observations,forecast=forecast,refresh=refresh)
        import fleet
        import mobility as m
        sector=request["sector"]
        reports=bus.inputs["effective"]
        trip=fleet.plan(request["origin"],request["stops"],reports,sector=="waste",sector)
        if trip and any(m.is_closed(reports.get(e["road"],{}),e["a"],e["b"])
                        for e in trip["timeline"] if "road" in e):
            raise ValueError("رفض T4 مسارًا يمرّ بمقطع مغلق.")
        return trip


class Coordinator:
    def handle(self,bus,kind,payload):
        if kind=="dispatch.plan":
            return bus.ask("T5","T4","transportation.route.plan",payload)
        if kind=="dispatch.deliver":
            return bus.ask("T5",payload["sector"],"route.received",payload)
        if kind=="transportation.corridor.assess":
            row=bus.db.execute("SELECT body FROM fleet_receipts WHERE sector='healthcare' ORDER BY rowid DESC LIMIT 1").fetchone()
            plan=json.loads(row[0]) if row else {}
            current=(plan.get("status")=="ready" and payload.get("route_id")==plan.get("route_id")
                     and payload.get("road_state_version")==bus.revision)
            return dict(route_id=payload.get("route_id"),corridor_state="advisory_available" if current else "unavailable",
                        road_state_version=bus.revision,valid_until=bus.valid_until,simulated=True)
        if kind=="transportation.evacuation.plan":
            import fleet
            origin=fleet.point_node(payload.get("origin"))
            destinations=payload.get("destinations")
            if not isinstance(destinations,list) or not 1<=len(destinations)<=12:
                raise ValueError("اختر من وجهة إلى ١٢ وجهة تجريبية.")
            routes=[]
            for i,p in enumerate(destinations):
                stop=dict(node=fleet.point_node(p),name=str(i+1),service=0)
                plan=bus.ask("T5","T4","transportation.route.plan",dict(origin=origin,stops=[stop],sector="emergency"))
                if plan:
                    routes.append(dict(destination_index=i,eta_s=plan["arrival_seconds"],coordinates=plan["coordinates"]))
            return dict(routes=sorted(routes,key=lambda r:r["eta_s"]),road_state_version=bus.revision,
                        valid_until=bus.valid_until,simulated=True)
        if kind=="waste.fleet.summary":
            if not payload.get("object_id") or type(payload.get("sequence")) is not int or not payload.get("status"):
                raise ValueError("ملخص الأسطول غير مكتمل.")
            bus.db.execute("CREATE TABLE IF NOT EXISTS waste_summary(id TEXT PRIMARY KEY, sequence INTEGER, body TEXT)")
            bus.db.execute("""INSERT INTO waste_summary VALUES (?,?,?) ON CONFLICT(id) DO UPDATE
                SET sequence=excluded.sequence, body=excluded.body WHERE excluded.sequence>waste_summary.sequence""",
                (payload["object_id"],payload["sequence"],json.dumps(payload)))
            return {"received":True}
        raise ValueError("مهمة تنسيق غير معروفة.")


class SectorInbox:
    def handle(self,bus,kind,payload):
        if kind!="route.received":
            bus.db.execute("""CREATE TABLE IF NOT EXISTS sector_events(
                recipient TEXT, topic TEXT, segment TEXT, revision INTEGER, body TEXT,
                PRIMARY KEY(recipient,topic,segment))""")
            bus.db.execute("INSERT OR REPLACE INTO sector_events VALUES (?,?,?,?,?)",
                          (payload["recipient"],kind,payload.get("segment_id",""),bus.revision,json.dumps(payload)))
            return {"received":True}
        bus.db.execute("INSERT OR IGNORE INTO fleet_receipts VALUES (?,?,?,?)",
                       (payload["sector"],payload["version"],payload["updated"],json.dumps(payload)))
        return {"recipient":payload["sector"],"version":payload["version"]}


class Network:
    def __init__(self,db,clock,roads,revision):
        self.db,self.clock,self.roads,self.revision=db,clock,roads,revision
        self.handlers=dict(T1=Monitor(),T2=Roads(),T3=Predictor(),T4=Optimizer(),T5=Coordinator())
        self.handlers.update({sector:SectorInbox() for sector in
                             ("water","waste","agriculture","emergency","education","healthcare")})
        self.trace=[]
        self.correlation=uuid4().hex
        # A fixed mock week keeps a selected weekday reproducible across computers.
        self.timestamp=(datetime.fromisoformat("2026-12-06T00:00:00+02:00")
                        +timedelta(days=clock["day"],minutes=30*clock["slot"])).isoformat()
        self.inputs={}
        self.valid_until=(datetime.fromisoformat(self.timestamp)+timedelta(minutes=30)).isoformat()

    def ask(self,source,target,kind,payload):
        message=uuid4().hex
        self.trace.append(dict(sender=source,receiver=target,type=kind,id=message))
        result=self.handlers[target].handle(self,kind,payload)
        self.trace.append(dict(sender=target,receiver=source,type=kind+".result",reply_to=message))
        return result

    def publish_inputs(self,inputs,changes):
        for r in changes:
            topic={"closed":"transportation.road.closed","open":"transportation.road.reopened",
                   "slow":"transportation.road.updated"}[r["state"]]
            for sector in ("healthcare","water","emergency","waste","agriculture"):
                self.ask("T2",sector,topic,dict(segment_id=r["id"],state=r["state"],delay_s=r.get("delay_s",0),
                    approval_ref=r["approval_ref"],road_state_version=self.revision,recipient=sector))
        for road,reading in inputs["observed"].items():
            self.ask("T1","waste","transportation.traffic.updated",dict(segment_id=road,recipient="waste",
                     congestion_state=reading["traffic"],observed_at=self.timestamp,missing=reading["missing"],
                     valid_until=self.valid_until,road_state_version=self.revision))
        for zone in ZONES:
            rows=[v for v in inputs["forecast"].values() if v["zone"]==zone]
            if rows:
                # Standardised 60-second reference segment, using T4's forecast multipliers.
                delay=sum({"clear":0,"busy":36,"heavy":84}[v["forecast"]] for v in rows)/len(rows)
                self.ask("T3","education","transportation.delay.summary",dict(recipient="education",
                    segment_id=zone,zone_id=zone,dataset_id="mock-occupancy-4w",window_start=self.timestamp,
                    window_end=self.valid_until,mean_delay_s=round(delay),source_ref="traffic_history.json",data_kind="forecast"))
