"""Run the blocked and promoted cases on a fresh local Release Guard cluster."""

import json
import subprocess
import time
from datetime import datetime, timezone

KUBECTL = ["kubectl", "--context", "kind-release-guard", "-n", "release-guard"]
ACTIVE = "http://ticket-active:8080"


def run(*arguments, check=True):
    return subprocess.run(
        [*KUBECTL, *arguments], capture_output=True, text=True, check=check, timeout=25
    )


def objects(resource, *arguments):
    return json.loads(run("get", resource, *arguments, "-o", "json").stdout)["items"]


def until(fetch, description, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = fetch()
        if result is not None:
            return result
        time.sleep(2)
    raise RuntimeError(f"Timed out waiting for {description}. Inspect the rollout and analysis runs.")


def probe_active(build):
    pods = objects("pods", "-l", "app=release-guard")
    for pod in pods:
        if not any(
            row["type"] == "Ready" and row["status"] == "True"
            for row in pod.get("status", {}).get("conditions", [])
        ):
            continue
        result = run(
            "exec", pod["metadata"]["name"], "--",
            "python", "/app/probe.py", ACTIVE, build, check=False
        )
        if result.returncode == 0:
            return json.loads(result.stdout)
    return None


def candidate_patch(current, version, fault):
    containers = current["spec"]["template"]["spec"]["containers"]
    container = next(item for item in containers if item["name"] == "tickets")
    fault_variable = next(item for item in container["env"] if item["name"] == "FAULT")
    fault_variable["value"] = fault
    return {
        "spec": {
            "template": {
                "metadata": {"labels": {"build-id": version}},
                "spec": {"containers": containers},
            },
            "strategy": {
                "blueGreen": {"prePromotionAnalysis": {"args": [
                    {"name": "expected-build", "value": version}
                ]}}
            },
        }
    }


def submit(version, fault, expected_phase, active_build, failed_check=None):
    previous = {item["metadata"]["uid"] for item in objects("analysisruns")}
    rollout = json.loads(run("get", "rollout", "tickets", "-o", "json").stdout)
    patch = candidate_patch(rollout, version, fault)
    started = datetime.now(timezone.utc).isoformat()
    start_time = time.monotonic()
    run("patch", "rollout", "tickets", "--type", "merge", "-p", json.dumps(patch))

    def finished_analysis():
        terminal = {"Successful", "Failed", "Error", "Inconclusive"}
        for item in objects("analysisruns"):
            if item["metadata"]["uid"] not in previous and item.get("status", {}).get("phase") in terminal:
                return item
        return None

    analysis = until(finished_analysis, f"{version} analysis")
    phase = analysis["status"]["phase"]
    if phase != expected_phase:
        message = analysis["status"].get("message", "")
        raise RuntimeError(f"{version}: expected {expected_phase}, observed {phase}. {message}")

    # Look up the metric Job by the controller's analysis UID label.
    selector = "analysisrun.argoproj.io/uid=" + analysis["metadata"]["uid"]
    jobs = objects("jobs", "-l", selector)
    if len(jobs) != 1:
        raise RuntimeError(f"Expected exactly one probe job for {version}, found {len(jobs)}")
    job_name = jobs[0]["metadata"]["name"]
    candidate = json.loads(run("logs", "job/" + job_name).stdout)
    if candidate["observed"] != version:
        raise RuntimeError(f"Probe did not verify the expected candidate {version}")
    if candidate["passed"] != (phase == "Successful"):
        raise RuntimeError(f"Workflow evidence and rollout phase differ for {version}")
    if failed_check and not any(
        row["label"] == failed_check and row["outcome"] == "fail" for row in candidate["checks"]
    ):
        raise RuntimeError(f"{version} did not fail at the expected check: {failed_check}")
    active = until(lambda: probe_active(active_build), f"{active_build} on the active Service")
    return {
        "version": version,
        "phase": phase,
        "analysis_run": analysis["metadata"]["name"],
        "analysis_job": job_name,
        "started_at": started,
        "verified_ms": round((time.monotonic() - start_time) * 1000),
        "candidate_probe": candidate,
        "active_probe": active,
    }


def main():
    initial = json.loads(run("get", "rollout", "tickets", "-o", "json").stdout)
    if initial["spec"]["template"]["metadata"]["labels"]["build-id"] != "v1":
        raise RuntimeError("Use a fresh cluster before repeating the three-version replay.")
    baseline = until(lambda: probe_active("v1"), "v1 on the active Service")
    blocked = submit("v2", "regression", "Failed", "v1", failed_check="create ticket")
    promoted = submit("v3", "none", "Successful", "v3")
    print(json.dumps({
        "schema": "release-guard/cluster-v1",
        "simulated": False,
        "environment": "kind-release-guard",
        "baseline": baseline,
        "releases": [blocked, promoted],
    }, indent=2))


if __name__ == "__main__":
    main()
