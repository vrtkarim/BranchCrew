import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from branchcrew.dashboard import Dashboard
from branchcrew.parcel import ROOT


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.server = Dashboard(self.root, 0)
        self.addCleanup(self.server.server_close)
        server_thread = threading.Thread(target=self.server.serve_forever, args=(0.02,))
        server_thread.start()
        self.addCleanup(server_thread.join)
        self.addCleanup(self.server.shutdown)
        self.headers = {"Origin": self.server.origin, "Content-Type": "application/json"}
        self.ticket = json.loads((ROOT / "tickets/parcel-1.json").read_text())
        self.payload = {"project": "parcel", "ticket": self.ticket}

    def request(self, path, data=None, code=200, headers=None):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            body = None if data is None else json.dumps(data)
            client.request("GET" if data is None else "POST", path, body,
                           self.headers if headers is None else headers)
            response = client.getresponse()
            content = response.read()
            self.assertEqual(response.status, code, content[:200])
            if response.getheader("Content-Type").startswith("application/json"):
                return json.loads(content)
            return content.decode()
        finally:
            client.close()

    def test_page_and_static_assets_are_served_without_directory_listing(self):
        self.assertIn("Agent workflow", self.request("/"))
        self.assertIn("Start run", self.request("/app.js"))
        self.assertIn("@media", self.request("/style.css"))
        self.request("/../workflow.py", code=404)
        self.request("/api/runs/../patch", code=404)
        self.request("/api/runs", headers={"Host": "outside.invalid"}, code=403)

    def test_history_ignores_unfinished_reports_and_retrieves_patch(self):
        other = self.root / "broken"
        other.mkdir()
        (other / "report.json").write_text("{", encoding="utf-8")
        folder = self.root / "parcel-1-abc"
        folder.mkdir()
        (folder / "report.json").write_text(json.dumps({
            "ticket": self.ticket, "status": "fixed", "agents": {}, "checks": [],
        }), encoding="utf-8")
        (folder / "fix.patch").write_text("+new\n", encoding="utf-8")
        runs = self.request("/api/runs")["runs"]
        self.assertEqual([r["id"] for r in runs], [folder.name])
        self.assertEqual(self.request("/api/runs/parcel-1-abc/patch")["patch"], "+new\n")

    def test_no_cross_site_model_path_or_command_submission(self):
        for headers in ({}, {**self.headers, "Origin": "https://example.org"}):
            self.request("/api/runs", self.payload, 403, headers)
        for change in ({"mode": "ai"}, {"project": "../external"}, {"runner": "local"},
                       {"ticket": {**self.ticket, "id": "../../bad"}},
                       {"ticket": {**self.ticket, "example": {"source": "bad"}}}):
            self.request("/api/runs", {**self.payload, **change}, 400)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_live_report_busy_guard_and_finished_run(self):
        started = threading.Event()
        resume = threading.Event()

        def pause(*args):
            started.set()
            self.assertTrue(resume.wait(10))

        self.ticket["kind"] = "verify"
        with patch("branchcrew.workflow.java_checks", side_effect=pause):
            result = self.request("/api/runs", self.payload, 202)
            path = "/api/runs/" + result["id"]
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(self.request(path)["agents"]["testing"], "running")
                self.assertTrue(self.request("/api/runs")["busy"])
                self.request("/api/runs", self.payload, 409)
            finally:
                resume.set()
                self.assertTrue(self.server.slot.acquire(timeout=10))
                self.server.slot.release()
        report = self.request(path)
        self.assertEqual(report["status"], "verified")
        self.assertEqual(report["messages"][0]["outcome"], "passed")
        self.request(path + "/patch", code=404)
