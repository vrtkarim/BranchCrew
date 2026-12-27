"""The manager routes a ticket using the results from each specialist."""

import json
import subprocess
import tempfile
import time
from pathlib import Path

from . import repository
from .model import Codex
from .parcel import (
    HELD_OUT, PUBLIC, REGRESSION, SOURCE, Case, comparison_edits, java_checks, write_regression,
)


class Workflow:
    def __init__(self, ticket, mode, runs):
        runs.mkdir(parents=True, exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(prefix=ticket["id"] + "-", dir=runs)).resolve()
        self.repo = self.directory / "repo"
        self.ticket = ticket
        self.mode = mode
        self.model = Codex() if mode == "ai" else None
        self.report = {
            "ticket": ticket, "mode": mode, "agents": {}, "branches": {},
            "checks": [], "attempts": 0, "status": "running",
            "token_usage": self.model.usage if self.model else {},
        }

    def start_agent(self, role):
        branch = f"{self.ticket['id']}/{role}"
        print(f"{role.title()} -> {branch}", flush=True)
        self.report["agents"][role] = "running"
        directory = repository.worktree(self.repo, branch, role)
        self.report["branches"][role] = branch
        return directory

    def test(self):
        directory = self.start_agent("testing")
        checks = self.report["checks"]
        if java_checks(directory, [directory / PUBLIC], "baseline", checks):
            raise RuntimeError("Public tests already fail on the original revision")
        regression = directory / REGRESSION
        cases = [Case.parse(self.ticket["example"])]
        write_regression(regression, cases)
        failure = java_checks(directory, [directory / PUBLIC, regression], "reproduction", checks)
        if failure:
            self.report["failure"] = failure
            print("  " + failure.splitlines()[0], flush=True)
            if self.model:
                print("  Requesting an additional regression case from Codex", flush=True)
                cases.append(self.model.test_case(self.ticket))
                write_regression(regression, cases)
            repository.commit(directory, REGRESSION, "Reproduce the reported delivery charge")
        self.report["agents"]["testing"] = "completed"
        return regression if failure else None

    def develop(self, regression):
        directory = self.start_agent("developer")
        source = directory / SOURCE
        original = source.read_text(encoding="utf-8")
        if self.model:
            print("  Requesting a repair decision from Codex", flush=True)
            edits = [self.model.choose_edit(self.ticket, self.report["failure"], original)]
        else:
            edits = comparison_edits(original)
        for edit in edits:
            self.report["attempts"] += 1
            print(f"  Trying {edit.description}", flush=True)
            source.write_text(edit.source, encoding="utf-8", newline="\n")
            phase = f"attempt-{self.report['attempts']}"
            if not java_checks(directory, [directory / PUBLIC, regression], phase, self.report["checks"]):
                repository.commit(directory, SOURCE, "Correct the delivery fee boundary")
                self.report["edit"] = edit.description
                self.report["agents"]["developer"] = "completed"
                return
        source.write_text(original, encoding="utf-8", newline="\n")
        raise RuntimeError("The attempted edits failed the public or regression tests")

    def integrate(self):
        directory = self.start_agent("integration")
        branches = self.report["branches"]
        for role in ("testing", "developer"):
            repository.git(directory, "merge", "--no-ff", "--no-edit", branches[role])
        suites = [directory / PUBLIC, directory / REGRESSION, HELD_OUT]
        failure = java_checks(directory, suites, "validation", self.report["checks"])
        if failure:
            raise RuntimeError("Integration rejected: " + failure)
        patch = repository.git(directory, "diff", self.report["base_commit"], "HEAD")
        repository.git(self.repo, "merge", "--ff-only", branches["integration"])
        self.report["final_commit"] = repository.git(self.repo, "rev-parse", "HEAD").strip()
        (self.directory / "fix.patch").write_text(patch, encoding="utf-8", newline="\n")
        self.report["agents"]["integration"] = "completed"

    def run(self):
        start = time.monotonic()
        agents = self.report["agents"]
        agents["manager"] = "running"
        try:
            self.report["base_commit"] = repository.seed(self.repo)
            regression = self.test()
            if not regression:
                self.report["status"] = "not_reproduced"
            elif self.mode == "reproduce":
                self.report["status"] = "reproduced"
            else:
                self.develop(regression)
                self.integrate()
                self.report["status"] = "fixed"
            agents["manager"] = "completed"
        except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
            self.report["status"] = "failed"
            self.report["error"] = str(error)
            for role in agents:
                if agents[role] == "running":
                    agents[role] = "failed"
        finally:
            self.report["seconds"] = round(time.monotonic() - start, 3)
            path = self.directory / "report.json"
            path.write_text(json.dumps(self.report, indent=2) + "\n", encoding="utf-8")
            print(f"Report: {path}")
        return self.report
