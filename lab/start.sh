#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
for tool in docker kind kubectl; do
  command -v "$tool" >/dev/null || { echo "Install $tool to run the Kubernetes lab." >&2; exit 1; }
done
docker info >/dev/null
if kind get clusters | grep -qx release-guard; then
  echo 'A kind cluster named release-guard already exists. Use the existing lab or clean it up explicitly.' >&2
  exit 1
fi
kind create cluster --name release-guard --wait 120s
kind_context=(kubectl --context kind-release-guard)
"${kind_context[@]}" create namespace argo-rollouts
"${kind_context[@]}" -n argo-rollouts apply --server-side -f https://github.com/argoproj/argo-rollouts/releases/download/v1.10.2/install.yaml
"${kind_context[@]}" wait --for=condition=Established crd/rollouts.argoproj.io crd/analysisruns.argoproj.io crd/analysistemplates.argoproj.io --timeout=90s
"${kind_context[@]}" -n argo-rollouts rollout status deploy/argo-rollouts --timeout=120s
docker build -t release-guard:local .
kind load docker-image release-guard:local --name release-guard
"${kind_context[@]}" apply -f kubernetes.yaml
"${kind_context[@]}" -n release-guard wait --for=jsonpath='{.status.availableReplicas}'=1 rollout/tickets --timeout=120s
echo 'Lab ready. Run: python3 lab/replay_cluster.py'
