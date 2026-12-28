import argparse
import json
import re
import sys
from pathlib import Path

from .parcel import ROOT, Case
from .workflow import Workflow


def read_ticket(path):
    ticket = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(ticket, dict) or any(
        not isinstance(ticket.get(field), str) or not ticket[field].strip()
        for field in ("id", "title", "description")
    ):
        raise ValueError("A ticket needs an id, title and description")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", ticket["id"]):
        raise ValueError("Use a lowercase ticket id with letters, digits or hyphens")
    Case.parse(ticket.get("example"))
    return ticket


def main():
    parser = argparse.ArgumentParser(description="Run the BranchCrew Parcel workflow")
    parser.add_argument("mode", choices=("demo", "reproduce", "ai"))
    parser.add_argument("--ticket", type=Path, default=ROOT / "tickets/parcel-1.json")
    parser.add_argument("--runs-dir", type=Path, default=ROOT / ".branchcrew/runs")
    parser.add_argument("--runner", choices=("local", "docker"), default="local")
    args = parser.parse_args()
    try:
        ticket = read_ticket(args.ticket)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Manager: {ticket['id']} | {ticket['title']} ({args.mode})", flush=True)
    workflow = Workflow(ticket, args.mode, args.runs_dir, args.runner)
    report = workflow.run()
    print(f"Outcome: {report['status']}")
    if report["status"] == "failed":
        print(report["error"], file=sys.stderr)
        return 1
    if report["status"] == "fixed":
        print(f"Fixed checkout: {workflow.repo}")
        print(f"Patch: {workflow.directory / 'fix.patch'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
