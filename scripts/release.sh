#!/usr/bin/env bash
set -euo pipefail
namespace=${1:?namespace required}
shift
release=credit-scoring
old=$(helm list -n "$namespace" --filter '^credit-scoring$' --deployed -o json | jq -r '.[0].revision // empty')
helm upgrade --install "$release" deploy/k8s -n "$namespace" --atomic --wait --timeout 5m "$@"
if ! helm test "$release" -n "$namespace" --timeout 2m; then
    if [[ -n "$old" ]]; then
        helm rollback "$release" "$old" -n "$namespace" --wait --timeout 5m
    else
        helm uninstall "$release" -n "$namespace" --wait
    fi
    exit 1
fi
