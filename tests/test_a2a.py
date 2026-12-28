import json
import unittest
from http.client import HTTPConnection
from unittest.mock import Mock

from branchcrew import a2a


class PeerTests(unittest.TestCase):
    def setUp(self):
        self.execute = Mock(return_value={"outcome": "passed"})
        self.context = a2a.specialist("testing", "run-1", self.execute)
        self.peer = self.context.__enter__()
        self.addCleanup(self.context.__exit__, None, None, None)
        self.assignment = a2a.message("ROLE_USER", "run-1", {"skill": "testing"})

    def test_discovery_real_http_exchange_and_duplicate_protection(self):
        reply_id, data = a2a.exchange(self.peer, self.assignment)
        self.assertNotEqual(reply_id, self.assignment["messageId"])
        self.assertEqual(data["outcome"], "passed")
        with self.assertRaisesRegex(RuntimeError, "consumed"):
            a2a.exchange(self.peer, self.assignment)
        self.execute.assert_called_once_with({"skill": "testing"})

    def test_invalid_context_and_role_never_run(self):
        for change in ({"contextId": "run-2"}, {"role": "ROLE_AGENT"}, {"parts": []}):
            with self.subTest(change=change), self.assertRaisesRegex(RuntimeError, "assignment"):
                a2a.exchange(self.peer, {**self.assignment, **change})
        self.execute.assert_not_called()

    def test_reject_missing_token_and_unsupported_method(self):
        client = HTTPConnection("127.0.0.1", self.peer.server_port, timeout=5)
        self.addCleanup(client.close)
        client.request("POST", "/rpc", b"{}")
        self.assertEqual(client.getresponse().status, 401)
        client.request("POST", "/rpc", b'{"id":7,"jsonrpc":"2.0","method":"unknown"}',
                       {"Authorization": self.peer.authorization, "A2A-Version": "1.0"})
        reply = json.load(client.getresponse())
        self.assertEqual(reply["id"], 7)
        self.assertEqual(reply["error"]["code"], -32601)
        self.execute.assert_not_called()

    def test_worker_failure_propagates_to_manager(self):
        self.execute.side_effect = RuntimeError("Build unavailable")
        with self.assertRaisesRegex(RuntimeError, "Build unavailable"):
            a2a.exchange(self.peer, self.assignment)
