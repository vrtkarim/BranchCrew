"""The manager routes a ticket using the results from each specialist."""

import json
import subprocess
import tempfile
import time
from pathlib import Path

from . import repository
from .model import Codex
from .parcel import Case, comparison_edits, regression_source
from .project import PARCEL, REGRESSION, java_regression
from .runner import java_checks


class Workflow:
    def __init__(self, ticket, mode, runs, runner=None, project=PARCEL):
        self.project = project
        self.coverage = ticket.get("kind") == "coverage"
        self.runner = runner or ("local" if project is PARCEL else "docker")
        if project is not PARCEL and self.runner != "docker":
            raise ValueError("External projects require the Docker runner")
        if project is not PARCEL and mode == "ai":
            raise ValueError("External projects currently support demo and reproduce")
        runs.mkdir(parents=True, exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(prefix=ticket["id"] + "-", dir=runs)).resolve()
        self.repo = self.directory / "repo"
        self.ticket = ticket
        self.mode = mode
        self.model = Codex() if mode == "ai" else None
        self.report = {
            "ticket": ticket, "mode": mode, "runner": self.runner, "agents": {}, "branches": {},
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

    def check(self, directory, phase, extra=(), proposal=None):
        sources = [directory / path for path in self.project.sources]
        suites = [directory / path for path in self.project.public] + list(extra)
        return java_checks(self.runner, sources, suites, phase,
                           self.report["checks"], proposal)

    def test(self):
        directory = self.start_agent("testing")
        if self.check(directory, "baseline"):
            raise RuntimeError("Public tests already fail on the original revision")
        regression = directory / REGRESSION
        if self.project is PARCEL:
            cases = [Case.parse(self.ticket["example"])]
            content = regression_source(cases)
        else:
            content = java_regression(self.ticket["example"])
        failure = self.check(directory, "reproduction", [regression], {regression: content})
        if failure:
            if self.report["checks"][-1]["suite"] != regression.stem:
                raise RuntimeError("A passing public test failed during reproduction")
            self.report["failure"] = failure
            if self.coverage:
                self.report["needs_review"] = True
                raise RuntimeError("Coverage request contradicts current behavior: " + failure)
            print("  " + failure.splitlines()[0], flush=True)
            if self.model:
                print("  Requesting an additional regression case from Codex", flush=True)
                cases.append(self.model.test_case(self.ticket))
                content = regression_source(cases)
        if failure or self.coverage:
            regression.write_bytes(content)
            repository.commit(directory, REGRESSION, "Add the ticket's regression test")
        self.report["agents"]["testing"] = "completed"
        return regression if failure or self.coverage else None

    def candidates(self, directory):
        for path in self.project.sources:
            original = (directory / path).read_text(encoding="utf-8")
            if self.model:
                print("  Requesting a repair decision from Codex", flush=True)
                yield path, self.model.choose_edit(self.ticket, self.report["failure"], original)
            else:
                for edit in comparison_edits(original):
                    yield path, edit

    def develop(self, regression):
        directory = self.start_agent("developer")
        for path, edit in self.candidates(directory):
            source = directory / path
            self.report["attempts"] += 1
            print(f"  Trying {edit.description}", flush=True)
            proposal = {source: edit.source.encode("utf-8")}
            phase = f"attempt-{self.report['attempts']}"
            if not self.check(directory, phase, [regression], proposal):
                source.write_bytes(proposal[source])
                repository.commit(directory, path, "Fix the reproduced regression")
                self.report["edit"] = f"{path.as_posix()} / {edit.description}"
                self.report["agents"]["developer"] = "completed"
                return
        raise RuntimeError("The attempted edits failed the public or regression tests")

    def integrate(self):
        directory = self.start_agent("integration")
        branches = self.report["branches"]
        for role in ("testing", "developer"):
            if role in branches:
                repository.git(directory, "merge", "--no-ff", "--no-edit", branches[role])
        suites = [directory / REGRESSION, self.project.held_out]
        failure = self.check(directory, "validation", suites)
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
            self.report["base_commit"] = repository.seed(self.repo, self.project)
            regression = self.test()
            if not regression:
                self.report["status"] = "not_reproduced"
            elif self.mode == "reproduce":
                self.report["status"] = "verified" if self.coverage else "reproduced"
            else:
                if not self.coverage:
                    self.develop(regression)
                self.integrate()
                self.report["status"] = "covered" if self.coverage else "fixed"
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
