import contextlib
import http.client
import os
import socket
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import urlsplit
from unittest.mock import patch

from lab.probe import run_probe
from lab.replay_cluster import candidate_patch
from lab.service import TicketServer


@contextlib.contextmanager
def service(build, fault="none"):
    # Run the same HTTP request handlers offline using an AF_UNIX socket pair by
    # default. CI can repeat the suite through a real TCP listener.
    use_tcp = os.environ.get("RELEASE_GUARD_TCP_TESTS") == "1"
    with TicketServer(
        ("127.0.0.1", 0), build, fault, slow_read=0.2, bind_and_activate=use_tcp
    ) as server:
        if use_tcp:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
            thread.start()
            try:
                yield server, "http://127.0.0.1:" + str(server.server_port)
            finally:
                server.shutdown()
                thread.join()
            return

        def open_socket_pair(request, timeout):
            client, peer = socket.socketpair()
            client.settimeout(timeout)

            def respond():
                with peer:
                    server.finish_request(peer, ("127.0.0.1", 0))

            threading.Thread(target=respond, daemon=True).start()
            path = urlsplit(request.full_url).path
            body = request.data or b""
            framing = (
                f"{request.get_method()} {path} HTTP/1.0\r\n"
                f"Content-Length: {len(body)}\r\n\r\n"
            ).encode("ascii")
            try:
                client.sendall(framing + body)
                response = http.client.HTTPResponse(client)
                try:
                    response.begin()
                except OSError:
                    response.close()
                    raise
            finally:
                client.close()
            if response.status >= 400:
                raise HTTPError(request.full_url, response.status, response.reason, response.headers, response)
            return response

        with patch("lab.probe.urlopen", side_effect=open_socket_pair):
            yield server, "http://tickets.test"


class ProbeTests(unittest.TestCase):
    def test_healthy_candidate_creates_reads_and_cleans_up(self):
        with service("v3") as (server, url):
            result = run_probe(url, "v3")
            self.assertTrue(result["passed"])
            self.assertEqual(result["cleanup"], "deleted")
            self.assertEqual(server.tickets, {})

    def test_broken_candidate_is_ready_but_write_fails(self):
        with service("v2", "regression") as (_, url):
            result = run_probe(url, "v2")
            self.assertFalse(result["passed"])
            self.assertEqual([row["outcome"] for row in result["checks"]], ["pass", "pass", "fail", "skip"])
            self.assertIn("503", result["checks"][2]["detail"])

    def test_wrong_build_does_not_receive_a_write(self):
        with service("v1") as (server, url):
            result = run_probe(url, "v2")
            self.assertFalse(result["passed"])
            self.assertEqual(result["observed"], "v1")
            self.assertEqual(result["checks"][2]["outcome"], "skip")
            self.assertEqual(server.tickets, {})

    def test_wrong_payload_blocks_and_cleans_up(self):
        with service("v2", "payload") as (server, url):
            result = run_probe(url, "v2")
            self.assertFalse(result["passed"])
            self.assertEqual(result["checks"][3]["outcome"], "fail")
            self.assertEqual(server.tickets, {})

    def test_timeout_blocks_after_write(self):
        with service("v2", "timeout") as (server, url):
            result = run_probe(url, "v2", timeout=0.05)
            self.assertFalse(result["passed"])
            self.assertIn("deadline", result["checks"][3]["detail"])
            self.assertEqual(server.tickets, {})

    def test_atomic_candidate_update_preserves_container_configuration(self):
        current = {"spec": {"template": {"spec": {"containers": [
            {"name": "tickets", "image": "release-guard:local", "env": [{"name": "FAULT", "value": "none"}]}
        ]}}}}
        patch = candidate_patch(current, "v2", "regression")
        self.assertEqual(patch["spec"]["template"]["metadata"]["labels"]["build-id"], "v2")
        self.assertEqual(patch["spec"]["strategy"]["blueGreen"]["prePromotionAnalysis"]["args"][0]["value"], "v2")
        container = patch["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(container["image"], "release-guard:local")
        self.assertEqual(container["env"][0]["value"], "regression")


if __name__ == "__main__":
    unittest.main()
