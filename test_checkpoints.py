import json
import sqlite3
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import checkpoints
import mobility

STEP = timedelta(minutes=checkpoints.REFRESH_MINUTES)
# 02:00 and 10:00 Hebron time (UTC+2) on a fixed day
NIGHT = datetime(2026, 12, 7, 0, 0, tzinfo=timezone.utc)
DAY = datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc)


def gate_ids():
    return list(mobility.checkpoint_reports())


class CheckpointStatusTest(unittest.TestCase):
    def test_same_window_is_stable_and_deterministic(self):
        key = gate_ids()[0]
        a = checkpoints.status(key, DAY)
        self.assertEqual(a, checkpoints.status(key, DAY + timedelta(seconds=30)))
        self.assertEqual(a, checkpoints.status(key, DAY))

    def test_status_changes_over_time_with_all_three_states(self):
        for key in gate_ids():
            seen = [checkpoints.status(key, DAY + STEP * i) for i in range(600)]
            states = {s["state"] for s in seen}
            self.assertEqual(states, {"open", "slow", "closed"}, key)
            closed = sum(s["state"] == "closed" for s in seen) / len(seen)
            self.assertTrue(.03 < closed < .45, (key, closed))
            for s in seen:
                if s["state"] == "slow":
                    self.assertTrue(240 <= s["delay_s"] <= 1200)
                else:
                    self.assertEqual(s["delay_s"], 0)

    def test_night_has_more_closures_than_daytime(self):
        def closed_share(start):
            total = closed = 0
            for key in gate_ids():
                for d in range(40):
                    for i in range(60 // checkpoints.REFRESH_MINUTES):
                        t = start + timedelta(days=d) + STEP * i
                        total += 1
                        closed += checkpoints.status(key, t)["state"] == "closed"
            return closed / total
        self.assertGreater(closed_share(NIGHT), closed_share(DAY) + .08)


class CheckpointRefreshTest(unittest.TestCase):
    def test_first_status_is_initialisation_then_changes_become_events(self):
        reports = mobility.checkpoint_reports()
        touched, changed, events = checkpoints.refresh(reports, DAY)
        self.assertTrue(touched)
        self.assertEqual(events, [])           # nothing published for the very first status
        self.assertTrue(all("window" in r for r in reports.values()))
        self.assertEqual(checkpoints.refresh(reports, DAY), (False, [], []))  # same window: nothing to do
        previous = {key: dict(r) for key,r in reports.items()}
        later = DAY + STEP
        touched, changed, events = checkpoints.refresh(reports, later)
        self.assertTrue(touched)
        self.assertTrue(events)
        for r in events:
            self.assertTrue(r["approval_ref"].startswith("T2-CP-"))
            self.assertEqual(r["state"], checkpoints.status(r["id"], later, previous[r["id"]])["state"])
            self.assertTrue(r["valid_until"] > later.isoformat())


class CheckpointEndToEndTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def access(self, now, action=None, body=None):
        with mock.patch.object(mobility, "checkpoint_now", return_value=now), self.db:
            return mobility.access(self.db, action, body)

    def gates(self, view):
        return {r["id"]: r for r in view["reports"] if r["scope"] == "checkpoint"}

    def test_refresh_bumps_revision_and_notifies_sectors(self):
        first = self.access(DAY)
        before = self.gates(first)
        for i in range(1, 25):
            later = DAY + STEP * i
            second = self.access(later)
            after = self.gates(second)
            if any(before[k]["state"] != after[k]["state"] for k in before):
                break
            before = after
        self.assertGreater(second["revision"], first["revision"])
        moved = [k for k in before if before[k]["state"] != after[k]["state"]]
        self.assertTrue(moved)
        topics = {"closed": "transportation.road.closed", "open": "transportation.road.reopened",
                  "slow": "transportation.road.updated"}
        for k in moved:
            row = self.db.execute("SELECT body FROM sector_events WHERE recipient='water' AND segment=? AND topic=?",
                                  (k, topics[after[k]["state"]])).fetchone()
            self.assertIsNotNone(row, k)
            self.assertTrue(json.loads(row[0])["approval_ref"].startswith("T2-CP-"))
        # reading again inside the same window changes nothing
        again = self.access(later + timedelta(seconds=20))
        self.assertEqual(again["revision"], second["revision"])
        self.assertEqual({k: r["state"] for k, r in self.gates(again).items()},
                         {k: r["state"] for k, r in after.items()})

    def test_manual_report_holds_until_next_refresh(self):
        view = self.access(DAY)
        key = next(iter(self.gates(view)))
        view = self.access(DAY, "report", dict(id=key, state="closed", traffic="clear"))
        self.assertEqual(self.gates(view)[key]["state"], "closed")
        self.assertEqual(self.gates(self.access(DAY + timedelta(seconds=40)))[key]["state"], "closed")
        resumed = self.access(DAY + STEP)
        current = self.gates(resumed)[key]
        self.assertFalse(current["manual"])
        self.assertEqual(current["window"],checkpoints.window_index(DAY + STEP))
        self.assertIn("محاكاة",current["status_source"])

    def test_queue_continuity_and_clock(self):
        morning = self.access(DAY,"clock",{"day":0,"slot":16})
        before = self.gates(morning)
        self.assertTrue(all(r["context"]==[0,16] for r in before.values()))
        count=0
        for i in range(1,13):
            after=self.gates(self.access(DAY + STEP*i))
            for key,r in after.items():
                if before[key]["state"]==r["state"]=="slow":
                    count+=1
                    self.assertLessEqual(abs(before[key]["delay_s"]-r["delay_s"]),120)
            before=after
        self.assertGreater(count,0)
        weekend=self.gates(self.access(DAY + STEP*12,"clock",{"day":5,"slot":16}))
        self.assertLess(weekend[key]["load_pct"],before[key]["load_pct"])
        self.assertEqual(weekend[key]["context"],[5,16])


if __name__ == "__main__":
    unittest.main()
