#!/usr/bin/env bash
set -euo pipefail
ns=monitoring
here=$(cd "$(dirname "$0")" && pwd)
alertmanager_args=()
if [[ -n ${ALERTMANAGER_CONFIG_SECRET:-} ]]; then
    config_present=$(kubectl -n "$ns" get secret "$ALERTMANAGER_CONFIG_SECRET" \
        -o go-template='{{if index .data "alertmanager.yaml"}}yes{{end}}')
    if [[ "$config_present" != yes ]]; then
        echo "Secret $ALERTMANAGER_CONFIG_SECRET needs an alertmanager.yaml key" >&2
        exit 1
    fi
    alertmanager_args+=(--set-string "alertmanager.alertmanagerSpec.configSecret=$ALERTMANAGER_CONFIG_SECRET")
fi
helm repo add prometheus-community https://prometheus-community.github.io/helm-charts --force-update
helm repo add grafana https://grafana.github.io/helm-charts --force-update
helm repo update
helm upgrade --install prom prometheus-community/kube-prometheus-stack -n "$ns" --create-namespace \
    --version "${PROM_CHART_VERSION:-80.13.3}" -f "$here/prometheus.yaml" "${alertmanager_args[@]}" --wait --timeout 10m
kubectl apply -f "$here/app-observability.yaml" -f "$here/drift-gateway.yaml"
helm upgrade --install loki grafana/loki -n "$ns" --version "${LOKI_CHART_VERSION:-6.53.0}" \
    -f "$here/loki.yaml" --wait --timeout 8m
helm upgrade --install alloy grafana/alloy -n "$ns" --version "${ALLOY_CHART_VERSION:-1.5.1}" \
    -f "$here/alloy.yaml" --wait --timeout 5m
kubectl -n "$ns" create configmap scoring-dashboard --from-file=credit-scoring.json="$here/dashboard.json" \
    --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$ns" label configmap scoring-dashboard grafana_dashboard=1 --overwrite
