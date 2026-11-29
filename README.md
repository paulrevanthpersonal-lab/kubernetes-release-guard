<div align="center">

# Kubernetes Release Guard

**A Kubernetes preview gate that tests what a user actually needs.**

![Animated illustration showing a broken candidate blocked while stable v1 is still serving tickets, followed by a passing v3 candidate](./assets/release-replay.gif)

[Open the live demo](https://paulrevanthpersonal-lab.github.io/kubernetes-release-guard/) · [Run the Kubernetes lab](#run-the-kubernetes-lab) · [See the release rule](#what-the-release-decision-checks)

</div>

## What it does

A help-desk service can answer **“I’m alive”** and still fail when someone tries to create a ticket. Release Guard checks the second thing before it switches traffic to a new build.

Think of a school printer. Its power light tells you that it turned on. Printing a page tells you that a student can use it. In this lab, the Kubernetes readiness probe is the power light. Creating a ticket and reading it back is the test page.

The project has two entry points:

| Experience | What it runs | What it produces |
|---|---|---|
| **Browser replay** | A local simulation of readiness, build identity, a write, and a readback. It runs offline. | A step-by-step timeline and downloadable JSON marked as simulated. |
| **Kubernetes lab** | A containerized ticket API, two Kubernetes Services, and an Argo Rollouts pre-promotion Job on kind. | A JSON report with real analysis and workload probe evidence when the cluster lab runs successfully. |

The workload is a deliberately small, **CloudAtlas-style ticket API** with fictional, in-memory records. It has just enough behavior to show the failure clearly and can be deployed independently from the wider portfolio.

## The two-minute demo

1. Start with **stable v1**. It creates and returns a test ticket.
2. Deploy **candidate v2** to preview. Its readiness probe returns HTTP 200, but creating a ticket returns HTTP 503.
3. Watch the candidate fail analysis. Verify another ticket against the active Service. Users still reach v1.
4. Deploy **fixed candidate v3**. It creates a test ticket, reads back the same content, and passes. Verify that the active Service now reaches v3.

![Static illustration of a blocked release decision alongside the healthy stable service](./assets/release-decision.png)

The browser replay also shows a preview routed to the **wrong build** and a **timeout** during readback. Its healthy scenario uses a fresh standalone v2 fixture. The live cluster lab uses v1, broken v2, and fixed v3 in sequence.

## Architecture

![Release flow diagram showing a candidate preview Service, workflow gate, active Service, and user traffic](./assets/release-flow.svg)

| Component | Responsibility |
|---|---|
| **Ticket API** | Serves readiness, ticket creation, ticket readback, and cleanup. Every response includes a build ID. |
| **Preview Service** | Routes requests to the candidate while Argo Rollouts evaluates it. |
| **AnalysisTemplate** | Starts a short-lived Job that verifies readiness, identity, and the complete ticket workflow. |
| **Active Service** | Serves the current build. A failed candidate stays off this path. |
| **Evidence runner** | Captures the analysis result and probes the active Service after each decision. |

The candidate update sets the pod build label and the analysis argument together. The readiness check compares the expected build ID to the served build, and the write and read checks validate that identity again. A valid HTTP 200 with the wrong record fails the gate. Probe tickets are deleted after the check. The lab also records cleanup failures separately.

Argo Rollouts manages the Service selectors. This repository supplies the application workflow, the allowed promotion criteria, the evidence capture, and the four offline scenarios. [Argo blue-green release sequence](https://argo-rollouts.readthedocs.io/en/stable/features/bluegreen/) · [Argo Job-based analysis](https://argo-rollouts.readthedocs.io/en/stable/analysis/job/)

## Run the browser replay

Open [index.html](./index.html) in a browser from a local clone, or serve the repository with Python:

```sh
python3 -m http.server 8080 --bind 127.0.0.1
```

Visit `http://127.0.0.1:8080` on your computer. Choose a scenario, select **Replay scenario**, and open **Export JSON** to save the evidence. You can navigate by keyboard. The interface honors reduced-motion preferences. It requires no cloud account, network calls to third-party services, or package installation.

| Scenario | Readiness | Gate result | Active after decision |
|---|---|---|---|
| Workflow regression | Pass | Candidate write returns 503. Promotion blocked. | v1 |
| Healthy candidate | Pass | Candidate accepts and returns the ticket. Promotion allowed. | v2 |
| Wrong build | Pass | Preview returns v1 while the gate expects v2. Write skipped. | v1 |
| Probe timeout | Pass | Readback exceeds the deadline. Promotion blocked. | v1 |

The timeline time is relative to a simulated run. It is not a production latency measurement. The static browser replay does not connect to your cluster.

## Run the Kubernetes lab

Requires Docker with a running engine, [kind](https://kind.sigs.k8s.io/docs/user/quick-start/), `kubectl`, and Python 3.12 or later. The first run downloads the kind and controller images and the base Python image. It uses a local cluster with the fixed context `kind-release-guard`.

```sh
bash lab/start.sh
python3 lab/replay_cluster.py > cluster-evidence.json
```

The first command creates a cluster, installs the pinned Argo Rollouts controller, loads the locally built ticket image, and applies the Services and guard. The second command checks v1, applies broken v2, and waits for a failed analysis plus a passing active v1 check. It then applies fixed v3 and waits for successful analysis and a passing active v3 check.

To inspect the runtime evidence:

```sh
kubectl --context kind-release-guard -n release-guard get rollouts,analysisruns,jobs
kubectl --context kind-release-guard -n release-guard get svc ticket-active ticket-preview -o wide
```

The JSON report includes the AnalysisRun name, the probe Job, each checked response, whether the probe ticket was cleaned up, and elapsed time through active verification. That elapsed time includes rollout and evidence checks. In the blocked case the release prevented a change in the active Service, so the elapsed time is not an outage recovery time.

When finished, remove the disposable cluster:

```sh
kind delete cluster --name release-guard
```

Repeat on a fresh cluster for the same v1 → v2 → v3 sequence. If Docker is unavailable, use the browser replay or the optional cluster workflow in GitHub Actions.

## What the release decision checks

1. **Readiness** · Does `GET /health` respond with HTTP 200 and the expected health body?
2. **Build identity** · Does the responding build equal the revision intended for promotion?
3. **Write** · Does the candidate create a fresh synthetic ticket and return the submitted summary?
4. **Readback** · Can that same build return that exact ticket?
5. **Active route** · After the controller's decision, which build actually handles a passing check?

Sample simulated evidence:

```json
{
  "schema": "release-guard/replay-v1",
  "simulated": true,
  "scenario": "regression",
  "outcome": "blocked",
  "reason": "Create ticket"
}
```

The probe exits with zero only after every required workflow check passes. A failed dependency, response mismatch, or time limit produces a nonzero result. The optional cluster runner compares that evidence with the AnalysisRun phase and fails when they disagree.

## Verify the project

```sh
node --test tests/*.test.cjs
python3 -m unittest discover -s tests
bash -n lab/start.sh
```

The JavaScript suite checks release decisions against fixtures. The Python suite exercises the actual HTTP request and response handlers through local socket pairs. To repeat the Python tests through a TCP listener:

```sh
RELEASE_GUARD_TCP_TESTS=1 python3 -m unittest discover -s tests
```

[The CI workflow](./.github/workflows/verify.yml) runs both test modes on pushes and pull requests. Its manual `cluster` option runs the full kind and Argo lab. A verified run blocked v2 after its ticket write failed, confirmed v1 was still active, and then promoted v3 after a passing ticket write and read. [Verified workflow run](https://github.com/paulrevanthpersonal-lab/kubernetes-release-guard/actions/runs/46231822949) · [Recorded cluster evidence](./examples/cluster-evidence.json)

In that run the first decision and active-service verification took 9.7 seconds. The corrected candidate and active-service verification took 9.5 seconds. These figures include polling and describe one test cluster.

Open **Recorded cluster runs** in the web console to inspect that evidence. The import control also accepts fresh JSON produced by `lab/replay_cluster.py`. Imported reports are displayed as supplied, and a successful display does not independently establish the provenance of the file.

## Project map

| Path | Contents |
|---|---|
| `index.html`, `style.css`, `app.js` | Responsive console, interactive replay, and evidence export |
| `engine.js` | Deterministic browser decisions and example reports |
| `lab/service.py`, `lab/probe.py` | Ticket workload and real HTTP workflow check |
| `lab/kubernetes.yaml` | Namespace, two Services, the analysis Job, and the Rollout |
| `lab/start.sh`, `lab/replay_cluster.py` | Local setup and evidence collection |
| `assets/` | Architecture illustration, static image, and animated release replay |
| `tests/` | Scenario and workload behavior tests |

The assets in the README illustrate the scenario. To regenerate the PNG and GIF, install Pillow and run `python3 assets/render_animation.py`.

## Portfolio and first paid pilot

**Interview walkthrough:** “The pods were ready, so I tested the actual user workflow on the preview Service. The candidate failed while creating a ticket. Argo held the traffic switch. I then verified the stable endpoint and repeated the same check on the corrected release.”

**What I could offer:** Set up one staging workflow check for a small team that already deploys on Kubernetes. A **$149 pilot** is a price to test with one buyer. Define the workflow, expected response, timeout, staging environment, and report before quoting. Deliver a passing check, a deliberately failing staging check, and a handoff guide. Ask whether the team wants a second workflow before expanding scope.

| Spending allowance | USD |
|---|---:|
| Local run and open-source tooling | $0 |
| Optional CI usage | $15 |
| Optional temporary cloud staging | $35 |
| Optional report-writing experiments | $15 |
| Optional demo hosting or domain | $15 |
| Buyer discovery and pilot preparation | $20 |
| Unspent reserve | $100 |
| **Planned ceiling** | **$200** |

The demo runs with fictional records and one replica per build. For a customer pilot, use a dedicated test account and a safe staging data store. Keep production credentials and real tickets out of the repository. The release gate is deterministic. Report-writing automation can be explored separately if it adds value.
