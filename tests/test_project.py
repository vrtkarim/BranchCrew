import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from branchcrew.__main__ import read_ticket
from branchcrew.project import Project, REGRESSION, java_regression
from branchcrew.repository import git
from branchcrew.workflow import Workflow

ROOT = Path(__file__).resolve().parents[1]
SHIFTS = ROOT / "examples/shifts"
HELD_OUT = ROOT / "evaluation/shifts/DaytimeTest.java"
TICKET = ROOT / "tickets/shifts-coverage.json"


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="branchcrew snapshot ")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.project = Project.load(SHIFTS, HELD_OUT)
        self.ticket = read_ticket(TICKET, self.project)

    def test_custom_snapshot_cannot_run_on_host(self):
        with self.assertRaisesRegex(ValueError, "Docker"):
            Workflow(self.ticket, "demo", self.base, "local", self.project)
        self.assertFalse(list(self.base.iterdir()))

    def test_java_call_accepts_only_method_names_and_integers(self):
        for field, value in (("method", "A.b();run"), ("args", [True]), ("expected", 2**31)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                java_regression({**self.ticket["example"], field: value})

    def test_snapshot_rejects_reserved_and_duplicate_files(self):
        for folder in ("src", "test"):
            (self.base / folder).mkdir()
        (self.base / "src/Example.java").touch()
        for name in ("Example.java", "RegressionTest.java", "DaytimeTest.java", "-Flag.java"):
            file = self.base / "test" / name
            file.touch()
            with self.subTest(name=name), self.assertRaises(ValueError):
                Project.load(self.base, HELD_OUT)
            file.unlink()

    def test_unknown_ticket_kind_is_not_a_bug_fix_request(self):
        path = self.base / "ticket.json"
        path.write_text(json.dumps({**self.ticket, "kind": "unknown"}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "kind"):
            read_ticket(path, self.project)

    def test_coverage_merges_only_testing_branch(self):
        with patch("branchcrew.runner.docker_check", return_value=None) as run:
            self.check_coverage()
        for call in run.call_args_list[:-3]:
            self.assertNotIn(HELD_OUT.name, call.args[0])
        self.assertEqual(run.call_args.args[1], HELD_OUT.stem)

    def check_coverage(self):
        workflow = Workflow(self.ticket, "demo", self.base, project=self.project)
        report = workflow.run()
        self.assertEqual(report["status"], "covered", report)
        self.assertEqual(set(report["agents"]), {"manager", "testing", "integration"})
        self.assertEqual(report["attempts"], 0)
        self.assertEqual(report["runner"], "docker")
        self.assertEqual(git(workflow.repo, "diff", "--name-only", report["base_commit"],
                             "main").strip(), REGRESSION.as_posix())
        self.assertIn("ShiftMinutes.between(720, 720)", (workflow.repo / REGRESSION).read_text())
        self.assertFalse((SHIFTS / REGRESSION).exists())
        self.assertNotIn(HELD_OUT.name, git(workflow.repo, "ls-files"))
        git(workflow.repo, "apply", "--check", "--reverse", str(workflow.directory / "fix.patch"))

    @unittest.skipUnless(os.getenv("BRANCHCREW_TEST_DOCKER") == "1", "requires Docker")
    def test_coverage_with_live_docker(self):
        self.check_coverage()

    def test_coverage_failure_is_escalated_without_changing_production(self):
        ticket = copy.deepcopy(self.ticket)
        ticket["example"]["expected"] = 1440
        workflow = Workflow(ticket, "demo", self.base, project=self.project)
        with patch("branchcrew.runner.docker_check", side_effect=[None, None, "wrong result"]):
            report = workflow.run()
        self.assertEqual(report["status"], "failed")
        self.assertTrue(report["needs_review"])
        self.assertEqual(set(report["agents"]), {"manager", "testing"})
        self.assertEqual(git(workflow.repo, "rev-parse", "main").strip(), report["base_commit"])
