import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from branchcrew.manager import decide, intent
from branchcrew.parcel import ROOT
from branchcrew.repository import git
from branchcrew.workflow import Workflow


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.ticket = json.loads((ROOT / "tickets/parcel-1.json").read_text())
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_explicit_kind_wins_over_inference(self):
        self.ticket["title"] = "Add regression tests for free delivery"
        self.assertEqual(intent(self.ticket), "coverage")
        self.ticket["kind"] = "verify"
        self.assertEqual(intent(self.ticket), "verify")

    def test_ambiguous_instructions_stop_before_git_or_model_access(self):
        self.ticket["title"] = "Add tests and fix the threshold"
        workflow = Workflow(self.ticket, "ai", self.root)
        report = workflow.run()
        self.assertEqual(report["status"], "needs_input")
        self.assertEqual(report["agents"], {"manager": "completed"})
        self.assertFalse(workflow.repo.exists())

    def test_verification_is_read_only_and_publishes_live_status(self):
        self.ticket["title"] = "Verify the delivery price"
        workflow = Workflow(self.ticket, "ai", self.root)
        def check(*args):
            live = json.loads((workflow.directory / "report.json").read_text())
            self.assertEqual(live["agents"]["testing"], "running")
            self.assertEqual(live["phase"], args[3])
            if args[3] == "reproduction":
                args[4].append({"suite": "RegressionTest", "passed": False, "phase": args[3]})
                return "wrong fee"
        with patch("branchcrew.workflow.java_checks", side_effect=check), \
             patch.object(workflow.model, "ask") as model:
            report = workflow.run()
        model.assert_not_called()
        self.assertEqual(report["status"], "reproduced")
        self.assertEqual(set(report["agents"]), {"manager", "testing"})
        self.assertEqual(git(workflow.repo, "rev-parse", "main").strip(), report["base_commit"])
        self.assertEqual(git(workflow.directory / "testing", "status", "--porcelain"), "")

    def test_review_depends_on_risk_and_attempt_history(self):
        result = {"outcome": "repaired", "retries": 0}
        self.assertEqual(decide(self.ticket, "demo", "bug", result).role, "integration")
        self.assertEqual(decide(self.ticket, "ai", "bug", result).role, "reviewer")
        retried = {**result, "retries": 1}
        self.assertEqual(decide(self.ticket, "demo", "bug", retried).role, "reviewer")
        self.ticket["title"] = "Incorrect billing threshold"
        self.assertEqual(decide(self.ticket, "demo", "bug", result).role, "reviewer")
