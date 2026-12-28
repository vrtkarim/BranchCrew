"""The manager routes a ticket using the results from each specialist."""

import json
import subprocess
import tempfile
import time
from itertools import islice
from pathlib import Path

from . import repository
from .model import Codex
from .parcel import Case, comparison_edits, regression_source
from .project import PARCEL, REGRESSION, java_regression, source_edit
from .runner import BuildError, java_checks


class Workflow:
    def __init__(self, ticket, mode, runs, runner=None, project=PARCEL):
        self.project = project
        self.coverage = ticket.get("kind") == "coverage"
        self.runner = runner or ("local" if project is PARCEL else "docker")
        if project is not PARCEL and self.runner != "docker":
            raise ValueError("External projects require the Docker runner")
        runs.mkdir(parents=True, exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(prefix=ticket["id"] + "-", dir=runs)).resolve()
        self.repo = self.directory / "repo"
        self.ticket = ticket
        self.mode = mode
        self.model = Codex() if mode == "ai" else None
        self.report = {
            "ticket": ticket, "mode": mode, "runner": self.runner, "agents": {}, "branches": {},
            "checks": [], "attempts": 0, "retries": 0, "rejections": [], "status": "running",
            "conflicts": [], "needs_review": False,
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

    def model_files(self, directory):
        return {path.as_posix(): (directory / path).read_text(encoding="utf-8")
                for path in self.project.sources + self.project.public}

    def test(self):
        directory = self.start_agent("testing")
        if self.check(directory, "baseline"):
            raise RuntimeError("Public tests already fail on the original revision")
        regression = directory / REGRESSION
        if self.project is PARCEL:
            cases = [Case.parse(self.ticket["example"])]
            content = regression_source(cases)
        else:
            if "example" in self.ticket:
                example = self.ticket["example"]
            else:
                example = self.model.java_case(self.ticket, self.model_files(directory))
                self.report["generated_case"] = example
            content = java_regression(example)
        failure = self.check(directory, "reproduction", [regression], {regression: content})
        if failure:
            if self.report["checks"][-1]["suite"] != regression.stem:
                raise RuntimeError("A passing public test failed during reproduction")
            self.report["failure"] = failure
            if self.coverage:
                self.report["needs_review"] = True
                raise RuntimeError("Coverage request contradicts current behavior: " + failure)
            print("  " + failure.splitlines()[0], flush=True)
            if self.model and self.project is PARCEL:
                print("  Requesting an additional regression case from Codex", flush=True)
                cases.append(self.model.test_case(self.ticket))
                content = regression_source(cases)
        if failure or self.coverage:
            regression.write_bytes(content)
            repository.commit(directory, REGRESSION, "Add the ticket's regression test")
        self.report["agents"]["testing"] = "completed"
        return regression if failure or self.coverage else None

    def candidates(self, directory, regression):
        if self.model and self.project is not PARCEL:
            files = self.model_files(directory)
            files[REGRESSION.as_posix()] = regression.read_text(encoding="utf-8")
            previous = None
            for _ in range(3):
                patch = self.model.java_patch(self.ticket, files, self.report["failure"], previous)
                yield source_edit(files, patch)
                previous = {"patch": patch, "error": self.report["rejections"][-1]["error"]}
            return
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
        for path, edit in islice(self.candidates(directory, regression), 12):
            source = directory / path
            self.report["attempts"] += 1
            self.report["retries"] = self.report["attempts"] - 1
            print(f"  Trying {edit.description}", flush=True)
            data = edit.source.replace("\r\n", "\n").encode("utf-8")
            if b"\r\n" in source.read_bytes():
                data = data.replace(b"\n", b"\r\n")
            phase = f"attempt-{self.report['attempts']}"
            try:
                failure = self.check(directory, phase, [regression], {source: data})
            except BuildError as error:
                failure = str(error)
            if failure:
                self.report["rejections"].append({"phase": phase, "file": path.as_posix(),
                                                   "error": failure})
                continue
            source.write_bytes(data)
            repository.commit(directory, path, "Fix the reproduced regression")
            self.report["edit"] = f"{path.as_posix()} / {edit.description}"
            self.report["agents"]["developer"] = "completed"
            return
        self.report["needs_review"] = True
        raise RuntimeError("The attempted edits failed the public or regression tests")

    def merge_branch(self, directory, branch):
        try:
            repository.git(directory, "merge", "--no-ff", "--no-edit", branch)
        except RuntimeError as error:
            unmerged = repository.git(directory, "diff", "--name-only", "--diff-filter=U", "-z")
            if not unmerged:
                raise
            paths = unmerged.rstrip("\0").split("\0")
            self.report["conflicts"].append({"branch": branch, "paths": paths})
            self.report["needs_review"] = True
            repository.git(directory, "merge", "--abort")
            raise RuntimeError(f"Merge conflict on {branch}: {', '.join(paths)}") from error

    def integrate(self):
        directory = self.start_agent("integration")
        branches = self.report["branches"]
        for role in ("testing", "developer"):
            if role in branches:
                self.merge_branch(directory, branches[role])
        suites = [directory / REGRESSION, self.project.held_out]
        failure = self.check(directory, "validation", suites)
        if failure:
            self.report["needs_review"] = True
            raise RuntimeError("Integration rejected: " + failure)
        patch = repository.git(directory, "diff", "--no-ext-diff", "--no-textconv",
                               self.report["base_commit"], "HEAD", raw=True)
        repository.git(self.repo, "merge", "--ff-only", branches["integration"])
        self.report["final_commit"] = repository.git(self.repo, "rev-parse", "HEAD").strip()
        (self.directory / "fix.patch").write_bytes(patch)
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
