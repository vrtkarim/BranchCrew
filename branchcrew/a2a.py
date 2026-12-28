"""Run-scoped A2A 1.0 JSON-RPC peers for synchronous specialist assignments."""

import json
import secrets
import threading
import uuid
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer

CARD = "/.well-known/agent-card.json"
SKILLS = {
    "testing": "Run the baseline and check the ticket's regression case.",
    "developer": "Repair a reproduced Java failure and test the proposal.",
    "reviewer": "Check the scope and format of production changes.",
    "integration": "Merge specialist branches and validate the resulting revision.",
}


def agent_card(role, url):
    return {
        "name": f"BranchCrew {role.title()}", "version": "1.0.0",
        "description": SKILLS[role],
        "supportedInterfaces": [{"url": url, "protocolBinding": "JSONRPC",
                                 "protocolVersion": "1.0"}],
        "capabilities": {"streaming": False, "pushNotifications": False},
        "securitySchemes": {"run": {"httpAuthSecurityScheme": {"scheme": "Bearer"}}},
        "securityRequirements": [{"schemes": {"run": {"list": []}}}],
        "defaultInputModes": ["application/json"], "defaultOutputModes": ["application/json"],
        "skills": [{"id": role, "name": role.title(), "description": SKILLS[role],
                    "tags": ["java", role]}],
    }


def message(sender, context, data):
    return {"messageId": str(uuid.uuid4()), "contextId": context, "role": sender,
            "parts": [{"data": data, "mediaType": "application/json"}]}


def unpack(value, sender, context):
    if (not isinstance(value, dict) or value.get("role") != sender
            or value.get("contextId") != context or not value.get("messageId")):
        raise ValueError("Invalid A2A role, context or message ID")
    parts = value.get("parts")
    if (not isinstance(parts, list) or len(parts) != 1 or not isinstance(parts[0], dict)
            or not isinstance(parts[0].get("data"), dict)):
        raise ValueError("Expected one structured A2A part")
    return parts[0]["data"]


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass

    def respond(self, value, status=200):
        body = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path != CARD:
            return self.send_error(404)
        self.respond(self.server.card)

    def do_POST(self):
        peer = self.server
        if self.path != "/rpc":
            return self.send_error(404)
        if not secrets.compare_digest(self.headers.get("Authorization", "").encode(),
                                      peer.authorization.encode()):
            return self.send_error(401)
        request_id = None

        def error(code, detail):
            self.respond({"jsonrpc": "2.0", "id": request_id,
                          "error": {"code": code, "message": detail}})

        if self.headers.get("A2A-Version") != "1.0":
            return error(-32009, "Unsupported A2A version")
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 256 * 1024:
                return self.send_error(413)
            request = json.loads(self.rfile.read(size))
        except (ValueError, RecursionError):
            return error(-32700, "Invalid JSON")
        if (not isinstance(request, dict) or request.get("jsonrpc") != "2.0"
                or type(request.get("id")) not in (str, int)):
            return error(-32600, "Invalid JSON-RPC request")
        request_id = request["id"]
        if request.get("method") != "SendMessage":
            return error(-32601, "Method not found")
        try:
            data = unpack(request["params"]["message"], "ROLE_USER", peer.context)
            if data.get("skill") != peer.role:
                raise ValueError("Skill mismatch")
        except (KeyError, ValueError, TypeError):
            return error(-32602, "Invalid specialist assignment")
        if peer.consumed:
            return error(-32600, "Assignment already consumed")
        peer.consumed = True
        try:
            result = peer.execute(data)
        except Exception as exc:
            return error(-32603, str(exc) or type(exc).__name__)
        self.respond({"jsonrpc": "2.0", "id": request_id,
                      "result": {"message": message("ROLE_AGENT", peer.context, result)}})


@contextmanager
def specialist(role, context, execute):
    """Each selected specialist serves one assignment on a private loopback port."""
    with HTTPServer(("127.0.0.1", 0), Handler) as peer:
        peer.context, peer.role, peer.execute = context, role, execute
        peer.consumed = False
        peer.authorization = "Bearer " + secrets.token_urlsafe(32)
        peer.url = f"http://127.0.0.1:{peer.server_port}/rpc"
        peer.card = agent_card(role, peer.url)
        thread = threading.Thread(target=peer.serve_forever, args=(0.025,), daemon=True)
        thread.start()
        try:
            yield peer
        finally:
            peer.shutdown()
            thread.join()


def exchange(peer, assignment):
    """Discover the endpoint and require the response to match the assignment."""
    client = HTTPConnection("127.0.0.1", peer.server_port, timeout=1800)
    try:
        client.request("GET", CARD)
        card = json.load(client.getresponse())
        interface = card["supportedInterfaces"][0]
        if (interface["protocolBinding"] != "JSONRPC" or interface["protocolVersion"] != "1.0"
                or interface["url"] != peer.url or card["skills"][0]["id"] != peer.role):
            raise RuntimeError("Incompatible specialist card")
        request_id = assignment["messageId"]
        request = {"jsonrpc": "2.0", "method": "SendMessage", "id": request_id,
                   "params": {"message": assignment}}
        client.request("POST", "/rpc", json.dumps(request).encode(), {
            "Content-Type": "application/json", "A2A-Version": "1.0",
            "Authorization": peer.authorization,
        })
        response = client.getresponse()
        if response.status != 200:
            raise RuntimeError(f"A2A request failed with HTTP {response.status}")
        reply = json.load(response)
        if reply.get("id") != request_id or reply.get("jsonrpc") != "2.0":
            raise RuntimeError("Mismatched JSON-RPC response")
        if "error" in reply:
            raise RuntimeError(reply["error"]["message"])
        result = reply["result"]["message"]
        return result["messageId"], unpack(result, "ROLE_AGENT", peer.context)
    except (HTTPException, KeyError, IndexError, TypeError, AttributeError) as error:
        raise RuntimeError("Invalid A2A response") from error
    finally:
        client.close()
