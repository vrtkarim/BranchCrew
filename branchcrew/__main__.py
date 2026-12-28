import argparse
import json
import sys
from pathlib import Path

from .parcel import ROOT
from .project import PARCEL, Project, validate_ticket
from .workflow import Workflow


def read_ticket(path, project=PARCEL, mode="demo"):
    ticket = json.loads(path.read_text(encoding="utf-8"))
    validate_ticket(ticket, project, mode)
    return ticket


def main():
    parser = argparse.ArgumentParser(description="Run a BranchCrew Java ticket")
    parser.add_argument("mode", choices=("demo", "reproduce", "ai", "dashboard"))
    parser.add_argument("--port", type=int, default=8765, help="Local dashboard port")
    parser.add_argument("--ticket", type=Path, default=ROOT / "tickets/parcel-1.json")
    parser.add_argument("--runs-dir", type=Path, default=ROOT / ".branchcrew/runs")
    parser.add_argument("--runner", choices=("local", "docker"))
    parser.add_argument("--project", type=Path, help="Java snapshot containing src/ and test/")
    parser.add_argument("--held-out", type=Path, help="Independent Java validation suite")
    args = parser.parse_args()
    if args.mode == "dashboard":
        from .dashboard import serve
        if not 0 <= args.port <= 65535:
            parser.error("Invalid dashboard port")
        serve(args.runs_dir, args.port)
        return 0
    if bool(args.project) != bool(args.held_out):
        parser.error("Provide --project and --held-out together")
    try:
        project = Project.load(args.project, args.held_out) if args.project else PARCEL
        ticket = read_ticket(args.ticket, project, args.mode)
        workflow = Workflow(ticket, args.mode, args.runs_dir, args.runner, project)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Manager: {ticket['id']} | {ticket['title']} ({args.mode})", flush=True)
    report = workflow.run()
    print(f"Outcome: {report['status']}")
    if report["status"] == "failed":
        print(report["error"], file=sys.stderr)
        return 1
    if report["status"] == "needs_input":
        print(report["decisions"][-1]["reason"], file=sys.stderr)
        return 2
    if report["status"] in ("fixed", "covered"):
        print(f"Validated checkout: {workflow.repo}")
        print(f"Patch: {workflow.directory / 'fix.patch'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
