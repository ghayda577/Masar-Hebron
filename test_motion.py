import json
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch

import fleet
import mobility


class MotionTests(unittest.TestCase):
    def test_all_vehicles_move_reroute_block_resume_and_finish(self):
        for sector in fleet.SECTORS:
            with self.subTest(sector=sector), closing(sqlite3.connect(":memory:")) as db:
                self.exercise(db,sector)

    def exercise(self, db, sector):
        def read(action=None, body=None, shared=None):
            with db:
                return next(j for j in fleet.access(db,action,body,shared)["jobs"] if j["sector"]==sector)

        def change(edge,state):
            with db:
                shared=mobility.access(db,"report",dict(id=edge["road"],edge=[edge["a"],edge["b"]],
                    state=state,traffic="clear",forecast="clear"))
                return read(shared=shared)

        with patch("fleet.time.time",return_value=1000) as clock:
            trip=read("start",{"sector":sector})
            timeline=trip["best"]["timeline"]
            first=next(e for e in timeline if e.get("road") and e["end"]>e["start"])
            clock.return_value=1000+(first["start"]+first["end"])/2/fleet.RATE
            moving=read()
            self.assertNotEqual(trip["origin"],moving["origin"])
            checked={first["road"]}
            for future in timeline:
                if not future.get("road") or future["road"] in checked:
                    continue
                checked.add(future["road"])
                rerouted=change(future,"closed")
                if rerouted["best"]:
                    break
                change(future,"open")
            else:
                self.fail("Expected at least one tested road with a feasible detour")
            self.assertEqual(moving["origin"],rerouted["origin"])
            self.assertEqual(rerouted["best"]["coordinates"][0],moving["origin"])
            self.assertNotIn(future["road"],[e.get("road") for e in rerouted["best"]["timeline"]])
            message=json.loads(db.execute("SELECT body FROM fleet_receipts WHERE sector=? ORDER BY rowid DESC LIMIT 1",(sector,)).fetchone()[0])
            self.assertEqual(message["position"],moving["origin"])
            self.assertEqual(message["route"],rerouted["best"])
            change(future,"open")
            blocked=change(first,"closed")
            self.assertIsNone(blocked["best"])
            clock.return_value+=2
            self.assertEqual(read()["origin"],blocked["origin"])
            resumed=change(first,"open")
            self.assertEqual(resumed["best"]["coordinates"][0],moving["origin"])
            clock.return_value+=resumed["best"]["seconds"]/fleet.RATE+2
            done=read()
            self.assertEqual(done["status"],"done")
            self.assertIsNone(done["playback"])
            self.assertEqual(read()["finished"],done["finished"])
