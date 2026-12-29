#!/usr/bin/env bash
# Create the Kubernetes Secret `repolens-secrets`, or add what an existing one is missing. Safe to run again.
#
#   deploy/k8s/create-secret.sh                    uses the current kubectl context
#   deploy/k8s/create-secret.sh --context staging  arguments are passed on to every kubectl call
#
# A new Secret gets a random sign-in secret, encryption key and database password. To use your own PostgreSQL, set
# REPOLENS_DATABASE_URL first. In an existing Secret only a missing or example (REPLACE-ME) sign-in secret or encryption
# key is filled in: a real value is never changed, because saved connections cannot be read without their key.
# Values are never printed, and never passed as command-line arguments.
set -euo pipefail

NS=repolens NAME=repolens-secrets
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
case "${1:-}" in -h | --help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;; esac
ARGS=("$@")

k() { kubectl ${ARGS[@]+"${ARGS[@]}"} "$@"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }
random_hex() { openssl rand -hex "$1"; }
fernet_key() { openssl rand -base64 32 | tr '+/' '-_'; }   # 32 random bytes, url-safe base64
value() { k -n "$NS" get secret "$NAME" -o "jsonpath={.data.$1}" | openssl base64 -d -A; }
needs_value() { # the same example words the API refuses (backend/repolens/config.py)
  case "$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')" in
    "" | *replace-me* | *replace_me* | *change-me* | *changeme* | *dev-insecure*) return 0 ;;
  esac
  return 1
}

command -v kubectl >/dev/null || die "kubectl is required"
command -v openssl >/dev/null || die "openssl is required"

# Each lookup must succeed: "could not ask the cluster" must never be read as "there is no Secret".
namespace="$(k get namespace "$NS" --ignore-not-found -o name)" || die "could not reach the cluster"
[ -n "$namespace" ] || k create -f "$HERE/namespace.yaml"
found="$(k -n "$NS" get secret "$NAME" --ignore-not-found -o name)" || die "could not read the Secret"

if [ -z "$found" ]; then
  volume="$(k -n "$NS" get pvc data-postgres-0 --ignore-not-found -o name)" || die "could not look for the database volume"
  [ -z "$volume" ] || die "there is no Secret $NAME, but the database volume data-postgres-0 exists. A new password would
not open that database, and a new key could not read its saved connections. Restore the old Secret from your copy. If the
data is not needed, delete the volume and run this again."
  password="$(random_hex 24)"
  url="${REPOLENS_DATABASE_URL:-postgresql+psycopg://repolens:$password@postgres:5432/repolens}"
  case "$url" in *[\"\\]* | *$'\n'*) die "REPOLENS_DATABASE_URL must not contain quotes, backslashes or line breaks" ;; esac
  k create -f - <<EOF
apiVersion: v1
kind: Secret
metadata: { name: $NAME, namespace: $NS }
type: Opaque
stringData:
  REPOLENS_JWT_SECRET: "$(random_hex 32)"
  REPOLENS_SECRET_KEY: "$(fernet_key)"
  REPOLENS_DATABASE_URL: "$url"
  REPOLENS_LLM_API_KEY: ""
  POSTGRES_PASSWORD: "$password"
EOF
else
  jwt="$(value REPOLENS_JWT_SECRET)" || die "could not read the Secret"
  key="$(value REPOLENS_SECRET_KEY)" || die "could not read the Secret"
  fields="" names=""
  if needs_value "$jwt"; then
    fields="\"REPOLENS_JWT_SECRET\":\"$(random_hex 32)\"" names="REPOLENS_JWT_SECRET"
  fi
  if needs_value "$key"; then
    fields="$fields${fields:+,}\"REPOLENS_SECRET_KEY\":\"$(fernet_key)\"" names="$names${names:+ and }REPOLENS_SECRET_KEY"
  fi
  if [ -z "$fields" ]; then
    echo "secret/$NAME already has both secrets; nothing changed"
    exit 0
  fi
  owner="$(k -n "$NS" get secret "$NAME" -o 'jsonpath={.metadata.ownerReferences[*].kind}')" || die "could not read the Secret"
  [ -z "$owner" ] || die "secret/$NAME is managed by $owner, which would undo a change made here. Add $names at its source."
  printf '{"stringData":{%s}}' "$fields" | k -n "$NS" patch secret "$NAME" --type merge --patch-file /dev/stdin
  echo "added $names; every other value is unchanged"
  case "$names" in *JWT*) [ -z "$jwt" ] || echo "The example sign-in secret was replaced: enter saved GitHub, Jira and model keys again in Settings." ;; esac
  echo "If the API is already running, restart it to use them: kubectl -n $NS rollout restart deployment/api"
fi
echo "Keep a copy of this Secret somewhere safe, apart from the database backups (docs/operations.md, What to back up)."
