import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from branchcrew.__main__ import read_ticket
from branchcrew.project import Project, REGRESSION, source_edit
from branchcrew.repository import commit, git
from branchcrew.runner import BuildError
from branchcrew.workflow import Workflow

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "src/ShiftMinutes.java"
CASE = {"method": "ShiftMinutes.between", "args": [1320, 360], "expected": 480}
FIX = {"path": SOURCE, "before": "Math.max(0, end - start)",
       "after": "Math.floorMod(end - start, 1440)"}
BROKEN = {**FIX, "after": "end -"}
WRONG = {**FIX, "after": "end + start"}


class PatchTests(unittest.TestCase):
    def test_patch_must_select_one_unique_production_fragment(self):
        source = "return Math.max(0, end - start);"
        files = {SOURCE: source, "test/Public.java": source}
        for change in ({"path": "../other.java"}, {"path": "test/Public.java"},
                       {"path": "src/Unknown.java"}, {"before": " "}, {"before": "missing"},
                       {"before": "a"}, {"after": FIX["before"]}, {"after": None},
                       {"after": "\x00"}, {"after": "a" * 131072}, {"command": "other"}):
            with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                source_edit(files, {**FIX, **change})
        path, edit = source_edit(files, FIX)
        self.assertEqual(path, Path(SOURCE))
        self.assertEqual(edit.source, "return Math.floorMod(end - start, 1440);")


class RepairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="branchcrew repairs ")
        self.addCleanup(tmp.cleanup)
        project = Project.load(ROOT / "examples/shifts", ROOT / "evaluation/shifts/OvernightTest.java")
        ticket = read_ticket(ROOT / "tickets/shifts-overnight.json", project, "ai")
        self.workflow = Workflow(ticket, "ai", Path(tmp.name), project=project)

    def exercise_retries(self):
        workflow = self.workflow
        original = (workflow.project.root / SOURCE).read_bytes()
        with patch.object(workflow.model, "ask", side_effect=[CASE, BROKEN, WRONG, FIX]) as ask:
            report = workflow.run()
        self.assertEqual(report["status"], "fixed", report)
        self.assertEqual(report["generated_case"], CASE)
        self.assertEqual(report["attempts"], 3)
        self.assertEqual(report["retries"], 2)
        self.assertEqual(len(report["rejections"]), 2)
        self.assertIn("compilation failed", ask.call_args_list[2].args[0])
        self.assertIn(WRONG["after"], ask.call_args_list[3].args[0])
        for call in ask.call_args_list:
            self.assertNotIn("OvernightTest", call.args[0])
        self.assertEqual(original, (workflow.project.root / SOURCE).read_bytes())
        self.assertIn(FIX["after"], (workflow.repo / SOURCE).read_text())
        self.assertEqual(git(workflow.repo, "status", "--porcelain"), "")
        git(workflow.repo, "apply", "--check", "--reverse", str(workflow.directory / "fix.patch"))
        self.assertEqual(set(git(workflow.repo, "diff", "--name-only", report["base_commit"],
                                 "main").splitlines()), {SOURCE, REGRESSION.as_posix()})
        self.assertEqual(report["checks"][-1],
                         {"phase": "validation", "suite": "OvernightTest", "passed": True})

    def simulate_builds(self):
        results = [None, None, "wrong duration", BuildError("Java compilation failed"),
                   "public regression", None, None, None, None, None]
        with patch("branchcrew.runner.docker_check", side_effect=results):
            self.exercise_retries()

    def test_feedback_reaches_developer_and_only_success_is_committed(self):
        self.simulate_builds()

    def test_patch_preserves_windows_source_line_endings(self):
        root = self.workflow.directory / "windows"
        shutil.copytree(self.workflow.project.root, root)
        source = root / SOURCE
        source.write_bytes(source.read_text(encoding="utf-8").replace("\n", "\r\n").encode())
        self.workflow.project = Project.load(root, self.workflow.project.held_out)
        self.simulate_builds()
        self.assertIn(b"1440);\r\n", (self.workflow.repo / SOURCE).read_bytes())

    @unittest.skipUnless(os.getenv("BRANCHCREW_TEST_DOCKER") == "1", "requires Docker")
    def test_live_docker_rejects_invalid_and_regressive_patches(self):
        self.exercise_retries()

    def test_exhaustion_preserves_main_and_requests_review(self):
        workflow = self.workflow
        results = [None, None, "wrong duration", "failed", "failed", "failed"]
        with patch("branchcrew.runner.docker_check", side_effect=results), \
             patch.object(workflow.model, "ask", side_effect=[CASE, WRONG, WRONG, WRONG]) as ask:
            report = workflow.run()
        self.assertEqual(ask.call_count, 4)
        self.assertTrue(report["needs_review"])
        self.assertEqual(report["status"], "failed")
        self.assertNotIn("integration", report["agents"])
        self.assertEqual(git(workflow.repo, "rev-parse", "main").strip(), report["base_commit"])
        self.assertFalse((workflow.directory / "fix.patch").exists())

    def test_conflicting_branch_is_reported_and_merge_is_aborted(self):
        workflow = self.workflow
        develop = workflow.develop

        def introduce_overlap(regression):
            # Simulate a second specialist changing the same line on the testing branch.
            checkout = regression.parent.parent
            source = checkout / SOURCE
            code = source.read_text(encoding="utf-8")
            source.write_text(code.replace(FIX["before"], "end - start"), encoding="utf-8")
            commit(checkout, SOURCE, "Concurrent change to duration")
            return develop(regression)

        with patch.object(workflow, "develop", side_effect=introduce_overlap), \
             patch.object(workflow.model, "ask", side_effect=[CASE, FIX]), \
             patch("branchcrew.runner.docker_check", side_effect=[None, None, "failed", None, None]):
            report = workflow.run()
        self.assertEqual(report["status"], "failed")
        self.assertEqual(report["agents"]["integration"], "failed")
        self.assertTrue(report["needs_review"])
        self.assertEqual(report["conflicts"], [
            {"branch": "shifts-overnight/developer", "paths": [SOURCE]},
        ])
        self.assertEqual(git(workflow.repo, "rev-parse", "main").strip(), report["base_commit"])
        self.assertEqual(git(workflow.directory / "integration", "status", "--porcelain"), "")
        self.assertFalse(any(c["phase"] == "validation" for c in report["checks"]))
        self.assertFalse((workflow.directory / "fix.patch").exists())
