"""Check a ticket workflow and print machine-readable evidence."""

import argparse
import json
import socket
import sys
import time
import uuid
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

CHECKS = ("readiness", "build identity", "create ticket", "read back ticket")


def request(base_url, path, timeout, method="GET", data=None):
    body = json.dumps(data).encode("utf-8") if data is not None else None
    outbound = Request(
        base_url.rstrip("/") + path,
        data=body,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    try:
        with urlopen(outbound, timeout=timeout) as response:
            payload = json.loads(response.read())
            return response.status, response.headers.get("X-Release-Build"), payload
    except HTTPError as response:
        with response:
            return response.code, response.headers.get("X-Release-Build"), {}
    except (TimeoutError, socket.timeout):
        raise RuntimeError("HTTP request exceeded the probe deadline") from None
    except URLError as error:
        raise RuntimeError("HTTP unavailable: " + str(error.reason)) from None
    except (UnicodeError, json.JSONDecodeError):
        raise RuntimeError("HTTP response did not contain valid JSON") from None


def run_probe(base_url, expected_build, timeout=3):
    run_id = uuid.uuid4().hex
    started = datetime.now(timezone.utc).isoformat()
    start_time = time.monotonic()
    rows = []
    observed = None
    ticket_id = None
    cleanup = "not required"

    def record(name, passed, detail):
        rows.append({"label": name, "outcome": "pass" if passed else "fail", "detail": detail})
        if not passed:
            raise RuntimeError(detail)

    try:
        status, observed, health = request(base_url, "/health", timeout)
        record(CHECKS[0], status == 200 and health == {"status": "ok"}, f"GET /health returned HTTP {status}")
        record(CHECKS[1], observed == expected_build, f"Expected {expected_build}, observed {observed}")
        summary = "release-check-" + run_id
        status, writer, ticket = request(base_url, "/tickets", timeout, "POST", {"summary": summary})
        if isinstance(ticket, dict):
            candidate_id = ticket.get("id")
            if isinstance(candidate_id, str) and len(candidate_id) == 32 and candidate_id.isalnum():
                ticket_id = candidate_id
        record(
            CHECKS[2],
            status == 201 and writer == expected_build and bool(ticket_id) and ticket.get("summary") == summary,
            f"POST /tickets returned HTTP {status} from {writer}",
        )
        status, reader, stored = request(base_url, "/tickets/" + ticket_id, timeout)
        payload_matches = stored == {"id": ticket_id, "summary": summary}
        record(
            CHECKS[3],
            status == 200 and reader == expected_build and payload_matches,
            f"GET /tickets/{ticket_id} returned HTTP {status} from {reader}; payload matched: {payload_matches}",
        )
    except RuntimeError as error:
        if not rows or rows[-1]["outcome"] != "fail":
            rows.append({"label": CHECKS[len(rows)], "outcome": "fail", "detail": str(error)})
    finally:
        if ticket_id:
            try:
                status, _, _ = request(base_url, "/tickets/" + ticket_id, timeout, "DELETE")
                cleanup = "deleted" if status == 200 else f"HTTP {status}"
            except RuntimeError as error:
                cleanup = str(error)

    for name in CHECKS[len(rows):]:
        rows.append({"label": name, "outcome": "skip", "detail": "Preceding check failed"})
    return {
        "schema": "release-guard/probe-v1",
        "run_id": run_id,
        "started_at": started,
        "duration_ms": round((time.monotonic() - start_time) * 1000),
        "service": base_url,
        "expected": expected_build,
        "observed": observed,
        "passed": all(row["outcome"] == "pass" for row in rows),
        "checks": rows,
        "cleanup": cleanup,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("expected_build")
    parser.add_argument("--timeout", type=float, default=3)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    result = run_probe(args.url, args.expected_build, args.timeout)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result["passed"] else 1)
