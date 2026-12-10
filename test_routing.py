import itertools
import sqlite3
import unittest
from unittest.mock import patch

import fleet
import mobility


class RoutingTests(unittest.TestCase):
    def test_exact_order_beats_nearest_stop_with_fixed_finish(self):
        # In a directed network the closest first stop can leave an expensive last leg.
        costs = {("O","A"):1, ("O","B"):3, ("A","B"):1, ("B","A"):1,
                 ("B","F"):50, ("A","F"):1}
        points = {node:[0,i] for i,node in enumerate("OABF")}
        def leg(a,b,reports,speed):
            cost = costs.get((a,b))
            if cost is not None:
                return dict(coordinates=[points[a],points[b]], seconds=cost,
                            cost_seconds=cost, meters=cost)
        stops = [dict(node=k,name=k,service=60) for k in "ABF"]
        with patch.object(mobility,"route",leg), patch.object(mobility,"NODES",points):
            trip = fleet.plan("O",stops,{},True,"waste")
            self.assertEqual([s["name"] for s in trip["stops"]],list("BAF"))
            self.assertEqual(trip["drive_seconds"],5)
            self.assertEqual(trip["seconds"],185)
            self.assertEqual(trip["arrival_seconds"],125)
            self.assertEqual(fleet.plan("O",stops,{},False,"education")["drive_seconds"],52)
            del costs["A","F"]
            del costs["B","F"]
            self.assertIsNone(fleet.plan("O",stops,{},True,"waste"))

    def test_real_graph_matches_exhaustive_ordering(self):
        reports = mobility.seed()["reports"]
        job = fleet.seed("waste",reports)
        stops = job["stops"]
        candidates = [fleet.plan(job["origin"],[*order,stops[-1]],reports,False,"waste")
                      for order in itertools.permutations(stops[:-1])]
        optimal = fleet.plan(job["origin"],stops,reports,True,"waste")
        self.assertEqual(optimal["seconds"],min(t["seconds"] for t in candidates if t))
        self.assertEqual(optimal["stops"][-1]["name"],stops[-1]["name"])

    def test_one_way_closure_and_forecast(self):
        graph = {"A":[("B","r",100)], "B":[]}
        with patch.object(mobility,"GRAPH",graph), patch.object(mobility,"NODES",{"A":[0,0],"B":[0,1]}):
            self.assertIsNone(mobility.route("B","A",{}))
            self.assertIsNone(mobility.route("A","B",{"r":{"state":"closed"}}))
            report = {"r":{"forecast":"heavy"}}
            predicted = mobility.route("A","B",report)["cost_seconds"]
            report["r"]["forecast_expired"] = True
            self.assertLess(mobility.route("A","B",report)["cost_seconds"],predicted)

    def test_seeded_jobs_and_receipts(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        with db:
            data = fleet.access(db)
        for job in data["jobs"]:
            trip = job["best"]
            self.assertEqual(job["status"],"ready")
            self.assertEqual(trip["seconds"],trip["drive_seconds"]+trip["service_seconds"])
            self.assertEqual(trip["arrival_seconds"],trip["stops"][-1]["eta"])
            self.assertEqual(next(m["eta"] for m in data["messages"] if m["sector"]==job["sector"]),
                             trip["arrival_seconds"])
