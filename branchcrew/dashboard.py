"""Local dashboard for persisted reports and bounded offline submissions."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .parcel import ROOT
from .project import PARCEL, Project, validate_ticket
from .workflow import Workflow

WEB = Path(__file__).with_name("web")
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
RUN_ID = r"[a-z0-9][a-z0-9_-]{0,63}"


def read_run(root, name, filename="report.json"):
    directory = root / name
    path = directory / filename
    if (not re.fullmatch(RUN_ID, name) or directory.resolve() != directory
            or path.is_symlink() or not path.is_file()):
        raise FileNotFoundError(name)
    if filename == "fix.patch":
        return path.read_text(encoding="utf-8")
    report = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(report, dict) or not isinstance(report.get("ticket"), dict):
        raise ValueError("Invalid report")
    report.update(run_id=name, updated=path.stat().st_mtime)
    return report


def history(root):
    rows = []
    for directory in root.iterdir():
        try:
            report = read_run(root, directory.name)
        except (OSError, ValueError, RuntimeError):
            continue
        ticket = report["ticket"]
        rows.append({"id": directory.name, "ticket": ticket.get("id"), "title": ticket.get("title"),
                     "status": report.get("status"), "updated": report["updated"]})
    return sorted(rows, key=lambda row: row["updated"], reverse=True)


class Dashboard(ThreadingHTTPServer):
    def __init__(self, runs, port=8765):
        self.root = runs.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.slot = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"

    def launch(self, payload):
        if not isinstance(payload, dict) or set(payload) != {"project", "ticket"}:
            raise ValueError("Expected a project and ticket")
        ticket = payload["ticket"]
        if payload["project"] == "parcel":
            project = PARCEL
        elif payload["project"] == "shifts":
            project = Project.load(ROOT / "examples/shifts", ROOT / "evaluation/shifts/DaytimeTest.java")
        else:
            raise ValueError("Unknown project")
        validate_ticket(ticket, project, "demo")
        if set(ticket) - {"id", "title", "description", "kind", "example"}:
            raise ValueError("Unexpected ticket fields")
        if not self.slot.acquire(blocking=False):
            return None

        def run():
            try:
                workflow.run()
            finally:
                self.slot.release()
        try:
            workflow = Workflow(ticket, "demo", self.root, project=project)
            threading.Thread(target=run, daemon=False).start()
            return workflow.directory.name
        except Exception:
            self.slot.release()
            raise


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def send(self, data, status=200, mime="application/json"):
        if mime == "application/json":
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                         "object-src 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        self.wfile.write(data)

    def trusted(self):
        return (f"http://{self.headers.get('Host')}" == self.server.origin
                and self.headers.get("Origin", self.server.origin) == self.server.origin)

    def do_GET(self):
        if not self.trusted():
            return self.send({"error": "Invalid host or origin"}, 403)
        path = urlsplit(self.path).path
        if path in ASSETS:
            filename, mime = ASSETS[path]
            return self.send((WEB / filename).read_bytes(), mime=mime)
        if path == "/api/runs":
            return self.send({"runs": history(self.server.root), "busy": self.server.slot.locked()})
        match = re.fullmatch(rf"/api/runs/({RUN_ID})(/patch)?", path)
        if match:
            try:
                name, patch = match.groups()
                if patch:
                    return self.send({"patch": read_run(self.server.root, name, "fix.patch")})
                return self.send(read_run(self.server.root, name))
            except (OSError, ValueError, RuntimeError):
                pass
        self.send({"error": "Run or resource unavailable"}, 404)

    def do_POST(self):
        if (not self.trusted() or self.headers.get("Origin") != self.server.origin
                or self.headers.get_content_type() != "application/json"):
            return self.send({"error": "Only same-origin JSON submissions are accepted"}, 403)
        if self.path != "/api/runs":
            return self.send({"error": "Unknown action"}, 404)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 16384:
                return self.send({"error": "Invalid ticket size"}, 413)
            name = self.server.launch(json.loads(self.rfile.read(size)))
        except (ValueError, RecursionError) as error:
            return self.send({"error": str(error)}, 400)
        except OSError:
            return self.send({"error": "Could not create the run"}, 500)
        if name is None:
            return self.send({"error": "A dashboard ticket is already running"}, 409)
        self.send({"id": name}, 202)


def serve(runs, port):
    with Dashboard(runs, port) as server:
        print(f"BranchCrew dashboard at {server.origin} (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
