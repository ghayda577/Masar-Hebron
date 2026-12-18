"""Local scenario simulator for the Hebron smart-city studio."""
import argparse
import json
import sqlite3
import checkpoints
import mobility
import fleet
from contextlib import closing
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
SCENARIOS = {item["id"]: item for item in CATALOG["scenarios"]}
DB = ROOT / "data/runs.sqlite3"


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db


def prepare():
    with closing(connect()) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, scenario TEXT NOT NULL, branch TEXT NOT NULL,
            position INTEGER NOT NULL, created TEXT NOT NULL)""")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT / "web"), **kwargs)

    def reply(self, value, status=200):
        data = json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/api/fleet","/api/agents") or path.startswith("/api/sectors/") and path.endswith(("/inbox","/events")):
            with closing(connect()) as db, db:
                data = fleet.access(db)
                if path=="/api/agents":
                    return self.reply(data["agents"])
                if path.endswith("/events"):
                    rows=db.execute("SELECT topic,body FROM sector_events WHERE recipient=? ORDER BY topic,segment",(path.split("/")[3],))
                    return self.reply([dict(topic=r[0],payload=json.loads(r[1])) for r in rows])
                if path != "/api/fleet":
                    row = db.execute("SELECT body FROM fleet_receipts WHERE sector=? ORDER BY rowid DESC LIMIT 1", (path.split("/")[3],)).fetchone()
                    return self.reply(json.loads(row[0]) if row else {"error":"Unknown sector"}, 200 if row else 404)
            return self.reply(data)
        if path in ("/fleet", "/roads", "/inbox", "/dispatch", "/agents"):
            self.path = "/index.html"
            return super().do_GET()
        if path in ("/api/mobility", "/api/healthcare/inbox", "/api/checkpoints"):
            with closing(connect()) as db, db:
                view = mobility.access(db)
                if path == "/api/healthcare/inbox":
                    fleet.access(db,shared=view)
                    saved = db.execute("SELECT body FROM fleet_jobs WHERE sector='healthcare'").fetchone()
                    if json.loads(saved[0]).get("managed"):
                        raw = db.execute("SELECT body FROM fleet_receipts WHERE sector='healthcare' ORDER BY rowid DESC LIMIT 1").fetchone()
                        latest = json.loads(raw[0])
                        view["healthcare"].update(recommended=latest["route"],ambulance=latest["position"],
                            eta_seconds=latest["eta"],received_at=latest["updated"],fleet_version=latest["version"],
                            status={"done":"completed","ready":"route_ready","blocked":"no_route"}[latest["status"]],
                            reason=latest["reason"])
            if path == "/api/checkpoints":
                return self.reply([checkpoints.public(r) for r in view["reports"] if r.get("scope")=="checkpoint"])
            return self.reply(view if path == "/api/mobility" else view["healthcare"])
        if path == "/api/catalog":
            return self.reply(CATALOG)
        if path == "/api/runs":
            with closing(connect()) as db:
                rows = db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 100")
                return self.reply([dict(row) for row in rows])
        if path.startswith("/api/"):
            return self.reply({"error": "Unknown endpoint"}, 404)
        super().do_GET()

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 4096:
                raise ValueError()
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError()
        except (ValueError, UnicodeError):
            return self.reply({"error": "Invalid JSON request"}, 400)
        path = urlsplit(self.path).path
        if path in ("/api/agents/clock","/api/agents/corridor","/api/agents/evacuation","/api/agents/fleet-summary"):
            try:
                with closing(connect()) as db, db:
                    simulation=path.endswith("/clock")
                    shared=mobility.access(db,"clock" if simulation else None,body)
                    result=fleet.access(db,shared=shared)
                    if not simulation:
                        import agents
                        bus=agents.Network(db,result["agents"]["clock"],{},shared["revision"])
                        bus.inputs={"effective":shared["routing_reports"]}
                        source,task={"/api/agents/corridor":("healthcare","transportation.corridor.assess"),
                                     "/api/agents/evacuation":("emergency","transportation.evacuation.plan"),
                                     "/api/agents/fleet-summary":("waste","waste.fleet.summary")}[path]
                        result=bus.ask(source,"T5",task,body)
                return self.reply(result)
            except ValueError as err:
                return self.reply({"error":str(err)},400)
        if path in ("/api/fleet/move","/api/fleet/stop","/api/fleet/arrive","/api/fleet/reset","/api/fleet/start","/api/fleet/clear"):
            try:
                with closing(connect()) as db, db:
                    result = fleet.access(db,path.rsplit("/",1)[1],body)
                return self.reply(result)
            except ValueError as err:
                return self.reply({"error":str(err)},400)
        if path in ("/api/emergency/ambulance", "/api/mobility/report"):
            try:
                with closing(connect()) as db, db:
                    view = mobility.access(db, "report" if path.endswith("/report") else "emergency", body)
                    fleet.access(db, shared=view)
                return self.reply(view)
            except ValueError as err:
                return self.reply({"error": str(err)}, 400)
        with closing(connect()) as db, db:
            if path == "/api/runs":
                scene = SCENARIOS.get(str(body.get("scenario")))
                branch = body.get("branch", "steps")
                if not scene or branch not in ("steps", "negative") or not scene.get(branch):
                    return self.reply({"error": "Unknown scenario or branch"}, 400)
                run_id = str(uuid4())
                db.execute("INSERT INTO runs VALUES (?, ?, ?, 0, ?)",
                           (run_id, scene["id"], branch, datetime.now(timezone.utc).isoformat()))
            elif path.startswith("/api/runs/") and path.endswith("/advance"):
                run_id = path.split("/")[3]
                row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
                if not row:
                    return self.reply({"error": "Unknown run"}, 404)
                position = body.get("position")
                limit = len(SCENARIOS[row["scenario"]][row["branch"]])
                if type(position) is not int or not 0 <= position < limit:
                    return self.reply({"error": "Invalid step"}, 400)
                db.execute("UPDATE runs SET position=position+1 WHERE id=? AND position=?",
                           (run_id, position))
            else:
                return self.reply({"error": "Unknown endpoint"}, 404)
            result = dict(db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())
            db.commit()
            self.reply(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    prepare()
    print(f"Hebron studio: http://127.0.0.1:{args.port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()

