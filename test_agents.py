import json
import sqlite3
import unittest
from statistics import mean

import fleet
import mobility


class TransportAgentsTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def simulate(self,day,slot):
        with self.db:
            obs=mobility.access(self.db,"clock",dict(day=day,slot=slot))
            return fleet.access(self.db,shared=obs)

    def test_forecast_changes_real_trip_and_messages(self):
        peak=self.simulate(0,16)
        quiet=self.simulate(0,43)
        weekend=self.simulate(5,16)
        for zone in ("school","work","mixed"):
            def score(data):
                return mean(v["percent"] for v in data["agents"]["forecast"].values() if v["zone"]==zone)
            self.assertGreater(score(peak),score(quiet))
            self.assertGreater(score(peak),score(weekend))
        bus=lambda d:next(j for j in d["jobs"] if j["sector"]=="education")
        self.assertGreater(bus(peak)["best"]["drive_seconds"],bus(quiet)["best"]["drive_seconds"])
        trace=peak["agents"]["trace"]
        links={(m["sender"],m["receiver"]) for m in trace}
        for pair in [("T1","T4"),("T2","T4"),("T3","T4"),("T5","T4"),("T5","education")]:
            self.assertIn(pair,links)
        self.assertTrue(any(v["missing"] for v in peak["agents"]["observed"].values()))
        info=peak["agents"]
        self.assertEqual(set(info["forecast"]),set(info["streets"]))
        self.assertTrue(all(len(s["lines"][0])>=2 for s in info["streets"].values()))
        self.assertNotEqual(bus(peak)["best"]["coordinates"],bus(quiet)["best"]["coordinates"])
        receipt=next(r for r in peak["messages"] if r["sector"]=="education")
        self.assertTrue(receipt["forecast_roads"])
        for road in receipt["forecast_roads"]:
            self.assertEqual(road["level"],info["forecast"][road["id"]]["forecast"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM sector_events WHERE recipient='education'").fetchone()[0],4)

    def test_road_review_rejects_bad_edge_and_publishes_approved_change(self):
        current=self.simulate(0,16)
        road=current["reports"][0]["id"]
        with self.assertRaises(ValueError),self.db:
            mobility.access(self.db,"report",dict(id=road,edge=["invalid","edge"],state="closed",traffic="busy"))
        with self.db:
            shared=mobility.access(self.db,"report",dict(id=road,state="closed",traffic="busy",forecast="fake"))
            fleet.access(self.db,shared=shared)
        r=next(r for r in shared["reports"] if r["id"]==road)
        self.assertTrue(r["approval_ref"].startswith("T2-"))
        self.assertNotEqual(r["forecast"],"fake")
        saved=self.db.execute("SELECT body FROM sector_events WHERE topic='transportation.road.closed' AND recipient='water'").fetchone()
        self.assertEqual(json.loads(saved[0])["approval_ref"],r["approval_ref"])

    def test_checkpoint_costs_on_all_vehicle_profiles(self):
        with self.db:
            initial=mobility.access(self.db)
        gates=[r for r in initial["reports"] if r["scope"]=="checkpoint"]
        self.assertEqual(len(gates),10)
        for gate in gates:
            a,b=gate["edge"]
            self.assertLess(gate["offset_m"],15)
            self.assertTrue(any(node==b and road==gate["road"] for node,road,_ in mobility.GRAPH[a]))
        gate=gates[0]
        a,b=gate["edge"]
        costs={}
        for state in ("open","slow","closed"):
            with self.db:
                view=mobility.access(self.db,"report",dict(id=gate["id"],state=state,traffic="clear"))
            reports=view["routing_reports"]
            for sector in fleet.SECTORS:
                trip=fleet.plan(a,[dict(name="stop",node=b)],reports,False,sector)
                if state=="closed":
                    self.assertFalse(trip and any(e["a"]==a and e["b"]==b for e in trip["timeline"]))
                elif state=="open":
                    costs[sector]=trip["drive_seconds"]
                else:
                    self.assertGreater(trip["drive_seconds"],costs[sector])
                    self.assertLessEqual(trip["drive_seconds"],costs[sector]+240)
