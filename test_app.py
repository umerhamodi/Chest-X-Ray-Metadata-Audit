from http.client import HTTPConnection
import json
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from app import Warehouse, make_server

class DashboardTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = TemporaryDirectory()
        cls.warehouse = Warehouse(cls.directory.name)
        cls.server = make_server(cls.warehouse, "127.0.0.1", 0)
        cls.worker = Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.worker.join(timeout=3)
        cls.server.server_close()
        cls.directory.cleanup()

    def request(self, method, path, headers=None, body=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            connection.request(method, path, headers=headers or {}, body=body)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def action(self, action):
        status, _, content = self.request("POST", f"/api/{action}",
                                          {"X-Pipeline-Action": "dashboard"})
        self.assertEqual(status, 200)
        return json.loads(content)

    def setUp(self):
        self.action("reset")
        self.action("load")

    def test_assets_and_dashboard(self):
        for path, content in (("/", b"Patient-disjoint splits"), ("/app.css", b".metrics"),
                              ("/app.js", b"render(data)")):
            status, headers, raw = self.request("GET", path)
            self.assertEqual(status, 200)
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertIn(content, raw)
        status, _, raw = self.request("GET", "/api/dashboard")
        d = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(d["counts"]["patients"], 360)
        self.assertEqual(d["patient_overlap"], 0)
        self.assertEqual(d["orphan_rows"], 0)
        self.assertEqual(sum(s["images"] for s in d["splits"]), d["counts"]["images"])
        self.assertTrue(all(s["patients"] > 0 for s in d["splits"]))
        self.assertEqual(d["counts"]["quarantine"], 4)

    def test_replay_is_idempotent(self):
        before = self.warehouse.snapshot()
        after = self.action("replay")
        self.assertEqual(after["counts"], before["counts"])
        self.assertEqual(after["last_batch"]["inserted"], 0)
        self.assertEqual(after["last_batch"]["unchanged"], before["counts"]["images"])
        self.assertEqual(after["last_batch"]["rejected"], 4)
        self.assertEqual(after["history"][0]["action"], "replay")

    def test_reports_are_csv_downloads(self):
        status, headers, data = self.request("GET", "/api/labels.csv")
        self.assertEqual(status, 200)
        self.assertIn("split-label-report.csv", headers["Content-Disposition"])
        lines = data.decode().splitlines()
        self.assertEqual(lines[0], "split,label,image_count")
        self.assertEqual(sum(int(x.rsplit(",", 1)[1]) for x in lines[1:]),
                         self.warehouse.snapshot()["counts"]["image_labels"])

    def test_reset_clears_rows_and_can_load_again(self):
        state = self.action("reset")
        self.assertEqual(state["history"], [])
        self.assertEqual(state["counts"]["images"], 0)
        self.assertEqual(len(state["splits"]), 3)
        self.assertGreater(self.action("load")["counts"]["images"], 0)

    def test_unsupported_mutations_and_uploads_are_rejected(self):
        self.assertEqual(self.request("POST", "/api/reset")[0], 403)
        self.assertEqual(self.request("POST", "/api/load",
                                      {"X-Pipeline-Action": "dashboard"}, b"fake payload")[0], 400)
        self.assertEqual(self.request("POST", "/api/unknown")[0], 404)
        self.assertEqual(self.request("GET", "/../pipeline.py")[0], 404)
