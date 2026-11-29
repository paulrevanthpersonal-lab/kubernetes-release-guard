"""Disposable ticket API used by the Kubernetes lab and integration tests."""

import json
import os
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class TicketServer(ThreadingHTTPServer):
    def __init__(self, address, build, fault="none", slow_read=8, *, bind_and_activate=True):
        self.build = build
        self.fault = fault
        self.slow_read = slow_read
        self.tickets = {}
        self.lock = threading.Lock()
        super().__init__(address, TicketHandler, bind_and_activate=bind_and_activate)


class TicketHandler(BaseHTTPRequestHandler):
    def respond(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Release-Build", self.server.build)
        try:
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # A timed-out probe can leave before the synthetic slow path responds.
            pass

    def do_GET(self):
        if self.path == "/health":
            self.respond(200, {"status": "ok"})
            return
        if not self.path.startswith("/tickets/"):
            self.respond(404, {"error": "route not found"})
            return

        ticket_id = self.path.removeprefix("/tickets/")
        if self.server.fault == "timeout":
            time.sleep(self.server.slow_read)
        with self.server.lock:
            ticket = self.server.tickets.get(ticket_id)
        if ticket is None:
            self.respond(404, {"error": "ticket not found"})
            return
        if self.server.fault == "payload":
            ticket = {**ticket, "summary": "wrong value"}
        self.respond(200, ticket)

    def do_POST(self):
        if self.path != "/tickets":
            self.respond(404, {"error": "route not found"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 1024:
                raise ValueError("invalid request length")
            payload = json.loads(self.rfile.read(size))
            summary = payload["summary"]
            if not isinstance(summary, str) or not summary.strip() or len(summary) > 200:
                raise ValueError("invalid summary")
        except (KeyError, TypeError, ValueError):
            self.respond(400, {"error": "invalid ticket"})
            return
        if self.server.fault == "regression":
            self.respond(503, {"error": "ticket creation unavailable"})
            return

        ticket_id = uuid.uuid4().hex
        ticket = {"id": ticket_id, "summary": summary}
        with self.server.lock:
            self.server.tickets[ticket_id] = ticket
        self.respond(201, ticket)

    def do_DELETE(self):
        if not self.path.startswith("/tickets/"):
            self.respond(404, {"error": "route not found"})
            return
        ticket_id = self.path.removeprefix("/tickets/")
        with self.server.lock:
            ticket = self.server.tickets.pop(ticket_id, None)
        self.respond(200 if ticket else 404, {"deleted": ticket is not None})


if __name__ == "__main__":
    with TicketServer(
        ("0.0.0.0", 8080), os.environ.get("BUILD_ID", "v1"), os.environ.get("FAULT", "none")
    ) as server:
        server.serve_forever()
