#!/bin/sh
# Scriptable rollback and feature-flag kill switch for MedClarity deployments (release.md
# Rollback & Roll-forward). Disables flags first; reverts deployments only when requested,
# matching the documented procedure.
#
# Usage:
#   infra/deploy/rollback.sh <development|staging|production> --flag <name|all> [--dry-run]
#   infra/deploy/rollback.sh <development|staging|production> --deployment [--dry-run]
#   infra/deploy/rollback.sh <development|staging|production> --flag <name|all> --deployment [--dry-run]
set -eu

usage() {
  sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//' >&2
  exit 2
}

[ "$#" -ge 1 ] || usage
environment=$1
shift

case "$environment" in
  development | staging | production) ;;
  *)
    echo "rollback.sh: unknown environment '$environment'" >&2
    usage
    ;;
esac

flag=""
deployment=0
dry_run=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --flag)
      [ "$#" -ge 2 ] || usage
      flag=$2
      shift 2
      ;;
    --deployment)
      deployment=1
      shift
      ;;
    --dry-run)
      dry_run=1
      shift
      ;;
    *) usage ;;
  esac
done

if [ -z "$flag" ] && [ "$deployment" -eq 0 ]; then
  usage
fi

namespace="medclarity-$environment"

flag_key() {
  case "$1" in
    prototype_access) printf '%s' FEATURE_PROTOTYPE_ACCESS ;;
    prescription_photo) printf '%s' FEATURE_PRESCRIPTION_PHOTO ;;
    consultation_history) printf '%s' FEATURE_CONSULTATION_HISTORY ;;
    settings_preferences) printf '%s' FEATURE_SETTINGS_PREFERENCES ;;
    *)
      echo "rollback.sh: unknown feature flag '$1'" >&2
      exit 2
      ;;
  esac
}

run() {
  if [ "$dry_run" -eq 1 ]; then
    printf '+ %s\n' "$*"
  else
    "$@"
  fi
}

disable_flag() {
  key=$(flag_key "$1")
  patch=$(printf '{"data":{"%s":"false"}}' "$key")
  echo "Disabling feature flag $1 ($key) in namespace $namespace"
  run kubectl --namespace "$namespace" patch configmap medclarity-feature-flags \
    --type merge --patch "$patch"
}

if [ -n "$flag" ]; then
  if [ "$flag" = "all" ]; then
    for name in prototype_access prescription_photo consultation_history settings_preferences; do
      disable_flag "$name"
    done
  else
    disable_flag "$flag"
  fi
  echo "Restarting deployments so the server and client reload the feature-flag ConfigMap"
  run kubectl --namespace "$namespace" rollout restart deployment/medclarity-server \
    deployment/medclarity-client
  run kubectl --namespace "$namespace" rollout status deployment/medclarity-server \
    --timeout=300s
  run kubectl --namespace "$namespace" rollout status deployment/medclarity-client \
    --timeout=300s
fi

if [ "$deployment" -eq 1 ]; then
  echo "Reverting server and client deployments to the previous release in namespace $namespace"
  run kubectl --namespace "$namespace" rollout undo deployment/medclarity-server
  run kubectl --namespace "$namespace" rollout undo deployment/medclarity-client
  run kubectl --namespace "$namespace" rollout status deployment/medclarity-server \
    --timeout=300s
  run kubectl --namespace "$namespace" rollout status deployment/medclarity-client \
    --timeout=300s
fi
