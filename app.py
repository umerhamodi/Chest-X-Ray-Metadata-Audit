"""Interactive synthetic chest X-ray metadata audit."""
from argparse import ArgumentParser
import csv
import io
import json
from pathlib import Path
import random
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tempfile import TemporaryDirectory
from threading import Lock
from datetime import datetime, timezone
from urllib.parse import urlsplit
from pipeline import SCHEMA, load, report

ROOT = Path(__file__).resolve().parent
SPLITS = ("train", "validation", "test")

def synthetic_batch(path):
    rng = random.Random(42)
    labels = ["No Finding", "Atelectasis", "Effusion", "Infiltration",
              "Nodule", "Pneumothorax", "Cardiomegaly", "Mass", "Edema"]
    with path.open("w", encoding="utf-8", newline="") as f:
        out = csv.writer(f)
        out.writerow(("Image Index", "Patient ID", "Finding Labels"))
        for p in range(1001, 1361):
            for i in range(1, rng.randint(2, 6)):
                key = rng.choices(labels, weights=[33, 16, 14, 13, 8, 7, 5, 3, 1])[0]
                if key != "No Finding" and rng.random() < 0.25:
                    key += "|" + rng.choice([l for l in labels[1:] if l != key])
                out.writerow((f"synthetic_{p}_{i:02}.png", p, key))
        out.writerows([
            ("", 1001, "Atelectasis"),
            ("synthetic_missing.png", "", "No Finding"),
            ("synthetic_contradictory.png", 1001, "No Finding|Edema"),
            ("synthetic_1001_01.png", 1002, "Infiltration"),
        ])

class Warehouse:
    def __init__(self, directory, preload=True):
        self.db = Path(directory) / "warehouse.sqlite"
        self.sample = Path(directory) / "synthetic.csv"
        self.lock = Lock()
        self.history = []
        self.last_batch = None
        synthetic_batch(self.sample)
        self._initialize()
        if preload:
            self.run("load")

    def _initialize(self):
        with sqlite3.connect(self.db) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(SCHEMA)

    def _read(self):
        data = report(self.db)
        lookup = {s["split"]: s for s in data["splits"]}
        data["splits"] = [lookup.get(s, {"split": s, "patients": 0, "images": 0}) for s in SPLITS]
        with sqlite3.connect(self.db) as db:
            data["quarantine"] = [
                {"reason": reason, "rows": count} for reason, count in db.execute(
                    "SELECT reason, count(*) FROM quarantine GROUP BY reason ORDER BY reason"
                )
            ]
            data["patient_overlap"] = db.execute("""
                SELECT count(*) FROM (
                    SELECT patient_id FROM patients GROUP BY patient_id
                    HAVING count(DISTINCT split) > 1
                )
            """).fetchone()[0]
        data["last_batch"] = self.last_batch
        data["history"] = list(reversed(self.history))
        return data

    def snapshot(self):
        with self.lock:
            return self._read()

    def run(self, action):
        with self.lock:
            if action == "reset":
                self.db.unlink(missing_ok=True)
                self._initialize()
                self.history.clear()
                self.last_batch = None
            elif action in {"load", "replay"}:
                self.last_batch = load(self.sample, self.db)
                self.history.append({
                    "action": action, "run": (self.history[-1]["run"] + 1 if self.history else 1),
                    "time": datetime.now(timezone.utc).strftime("%H:%M:%S UTC"),
                    **self.last_batch
                })
                self.history = self.history[-10:]
            else:
                raise ValueError("Unknown pipeline action")
            return self._read()

    def csv_report(self):
        with self.lock:
            f = io.StringIO()
            out = csv.writer(f)
            out.writerow(("split", "label", "image_count"))
            for entry in self._read()["labels"]:
                out.writerow((entry["split"], entry["label"], entry["images"]))
            return f.getvalue().encode()

ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
}

def make_server(warehouse, host, port):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status, payload, content_type, download=None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'")
            if download:
                self.send_header("Content-Disposition", f'attachment; filename="{download}"')
            self.end_headers()
            self.wfile.write(payload)

        def _json(self, status, obj):
            self._send(status, json.dumps(obj).encode(), "application/json; charset=utf-8")

        def do_GET(self):
            path = urlsplit(self.path).path
            if path in ASSETS:
                file, content_type = ASSETS[path]
                self._send(200, (ROOT / "web" / file).read_bytes(), content_type)
            elif path == "/api/dashboard":
                self._json(200, warehouse.snapshot())
            elif path == "/api/labels.csv":
                self._send(200, warehouse.csv_report(), "text/csv; charset=utf-8", "split-label-report.csv")
            else:
                self._json(404, {"error": "Page not found."})

        def do_POST(self):
            path = urlsplit(self.path).path
            if path not in {"/api/load", "/api/replay", "/api/reset"}:
                self._json(404, {"error": "Action not found."})
            elif self.headers.get("X-Pipeline-Action") != "dashboard":
                self._json(403, {"error": "Use the dashboard to run an action."})
            elif self.headers.get("Content-Length", "0") != "0":
                self._json(400, {"error": "This demo does not accept uploaded data."})
            else:
                try:
                    self._json(200, warehouse.run(path.rsplit("/", 1)[1]))
                except (ValueError, sqlite3.Error):
                    self._json(500, {"error": "The pipeline could not complete. Reset the demo and retry."})

    return ThreadingHTTPServer((host, port), Handler)

def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", default=8000, type=int)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="cxr-demo-") as directory:
        warehouse = Warehouse(directory)
        with make_server(warehouse, args.host, args.port) as server:
            print(f"Dashboard: http://localhost:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass

if __name__ == "__main__":
    main()
