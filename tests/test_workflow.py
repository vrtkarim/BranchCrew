import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from branchcrew.model import Codex
from branchcrew.workflow import Workflow

ROOT = Path(__file__).resolve().parents[1]
TICKET = ROOT / "tickets/parcel-1.json"
SOURCE = Path("src/ShippingQuote.java")
REGRESSION = Path("test/RegressionTest.java")


def git(repo, *args):
    return subprocess.check_output(["git", *args], text=True, cwd=repo).strip()


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="branchcrew test ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.ticket = json.loads(TICKET.read_text(encoding="utf-8"))

    def run_ticket(self, mode="demo", *, exit_code=0):
        ticket = self.base / "ticket.json"
        ticket.write_text(json.dumps(self.ticket), encoding="utf-8")
        runs = self.base / "runs"
        result = subprocess.run(
            [sys.executable, "-m", "branchcrew", mode, "--runs-dir", runs, "--ticket", ticket],
            cwd=ROOT, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, exit_code, result.stdout + result.stderr)
        runs_found = list(runs.glob("*/report.json"))
        self.assertEqual(len(runs_found), 1, result.stdout + result.stderr)
        self.run_dir = runs_found[0].parent
        self.repo = self.run_dir / "repo"
        return json.loads(runs_found[0].read_text(encoding="utf-8"))

    def test_reproduce_reports_original_charge_and_does_not_merge(self):
        report = self.run_ticket("reproduce")
        self.assertEqual(report["status"], "reproduced")
        self.assertIn("expected 0 cents, got 499", report["failure"])
        self.assertEqual(git(self.repo, "rev-parse", "main"), report["base_commit"])

    def test_demo_merges_agent_commits_and_keeps_the_seed_unchanged(self):
        seed = ROOT / "examples/parcel" / SOURCE
        original = seed.read_bytes()
        report = self.run_ticket()
        self.assertEqual(report["status"], "fixed")
        self.assertEqual(report["mode"], "demo")
        self.assertTrue(report["review"]["passed"])
        self.assertEqual([d["role"] for d in report["decisions"]],
                         ["testing", "developer", "reviewer", "integration", None])
        self.assertEqual([m["outcome"] for m in report["messages"]],
                         ["reproduced", "repaired", "approved", "integrated"])
        self.assertTrue(all(m["response_id"] for m in report["messages"]))
        self.assertEqual(seed.read_bytes(), original)
        base = report["base_commit"]
        for role, changed in (("testing", REGRESSION), ("developer", SOURCE)):
            branch = "parcel-1/" + role
            self.assertEqual(git(self.repo, "diff", "--name-only", base, branch), changed.as_posix())
            git(self.repo, "merge-base", "--is-ancestor", branch, "main")
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        git(self.repo, "apply", "--check", "--reverse", str(self.run_dir / "fix.patch"))
        self.assertNotEqual((self.repo / SOURCE).read_bytes(), original)
        self.assertFalse((self.repo / "test/HeldOutTest.java").exists())
        passed = {row["suite"] for row in report["checks"]
                  if row["phase"] == "validation" and row["passed"]}
        self.assertEqual(passed, {"ShippingQuoteTest", "RegressionTest", "HeldOutTest"})

    def test_non_reproduction_skips_development(self):
        self.ticket["example"] = {"subtotalCents": 4900, "weightGrams": 400, "expectedCents": 499}
        report = self.run_ticket()
        self.assertEqual(report["status"], "not_reproduced")
        self.assertNotIn("developer", report["agents"])
        self.assertEqual(git(self.repo, "rev-parse", "main"), report["base_commit"])

    def test_passing_example_in_ai_mode_can_close_without_model_access(self):
        self.ticket["example"] = {"subtotalCents": 5001, "weightGrams": 1200, "expectedCents": 0}
        workflow = Workflow(self.ticket, "ai", self.base)
        with patch.object(Codex, "ask", side_effect=RuntimeError("Model offline")):
            report = workflow.run()
        self.assertEqual(report["status"], "not_reproduced")
        self.assertNotIn("developer", report["agents"])

    def test_model_failure_cannot_silently_use_offline_search(self):
        workflow = Workflow(self.ticket, "ai", self.base)
        extra = {"subtotalCents": 5000, "weightGrams": 6000, "expectedCents": 299}
        with patch.object(Codex, "ask", side_effect=[extra, RuntimeError("Model offline")]):
            report = workflow.run()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["agents"]["developer"], "failed")
        self.assertEqual(git(workflow.repo, "rev-parse", "main"), report["base_commit"])
        self.assertFalse((workflow.directory / "fix.patch").exists())

    def test_incorrect_weight_rule_is_blocked_by_held_out_tests(self):
        # This ticket would make exactly 5000 g count as heavy.
        self.ticket["example"] = {"subtotalCents": 4999, "weightGrams": 5000, "expectedCents": 798}
        report = self.run_ticket(exit_code=1)
        self.assertEqual(report["status"], "failed")
        self.assertTrue(any(row["suite"] == "HeldOutTest" and not row["passed"]
                            for row in report["checks"]))
        self.assertTrue(report["needs_review"])
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(git(self.repo, "rev-parse", "main"), report["base_commit"])
        self.assertFalse((self.run_dir / "fix.patch").exists())

    def test_ticket_cannot_supply_a_git_ref_or_java_source(self):
        for field in ("id", "example"):
            with self.subTest(field=field):
                self.ticket = json.loads(TICKET.read_text(encoding="utf-8"))
                if field == "id":
                    self.ticket["id"] = "../outside"
                else:
                    self.ticket["example"]["subtotalCents"] = "0); System.exit(0); //"
                with tempfile.TemporaryDirectory(dir=self.base) as folder:
                    path = Path(folder) / "invalid.json"
                    path.write_text(json.dumps(self.ticket), encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, "-m", "branchcrew", "demo", "--ticket", path,
                         "--runs-dir", folder], cwd=ROOT, text=True, capture_output=True, timeout=20,
                    )
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertFalse(list(Path(folder).glob("*/repo")))
