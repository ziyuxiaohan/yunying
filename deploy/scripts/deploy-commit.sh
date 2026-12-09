#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
REF="${1:-}"
if [[ -z "$REF" ]]; then
  printf 'Usage: %s <git-commit-or-tag>\n' "$0" >&2
  exit 2
fi

cd "$ROOT"
if [[ -n "$(git status --porcelain)" ]]; then
  printf 'Refusing deployment: the server checkout has local changes.\n' >&2
  exit 1
fi
if [[ ! -f .env.local || ! -r .env.local ]]; then
  printf 'Missing readable server-local .env.local.\n' >&2
  exit 1
fi
if [[ ! -r .secrets/rds/ApsaraDB-CA-Chain.pem ]]; then
  printf 'Missing readable RDS CA at .secrets/rds/ApsaraDB-CA-Chain.pem.\n' >&2
  exit 1
fi

# Validate deployment mode without sourcing .env.local or exposing its values.
python3 - .env.local <<'PY'
import re
import sys
from pathlib import Path

values = {}
for line in Path(sys.argv[1]).read_text(encoding="utf-8-sig").splitlines():
    line = line.strip()
    if not line or line.startswith("#"):
        continue
    if line.startswith("export "):
        line = line[7:].strip()
    key, separator, value = line.partition("=")
    if separator:
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value

schema = values.get("APP_DB_SCHEMA", "linlin_dev")
if (schema != "yunying_uat" and not re.fullmatch(r"linlin_[a-z0-9_]{1,48}", schema)) or schema == "linlin_dev":
    raise SystemExit("APP_DB_SCHEMA must be yunying_uat or an isolated non-development linlin_ schema.")
if values.get("APP_COOKIE_SECURE", "true").lower() != "true":
    raise SystemExit("APP_COOKIE_SECURE must be true for the HTTPS test site.")
if values.get("JST_SYNC_ENABLED", "false").lower() != "false":
    raise SystemExit("JST_SYNC_ENABLED must remain false during initial customer testing.")
if not any(origin.strip().startswith("https://") for origin in values.get("APP_ORIGINS", "").split(",")):
    raise SystemExit("APP_ORIGINS must contain the HTTPS customer test origin.")
PY

git fetch --prune --tags origin
TARGET="$(git rev-parse --verify "$REF^{commit}")"
git checkout --detach "$TARGET"

COMPOSE=(docker compose -f "$ROOT/deploy/compose.yaml")
"${COMPOSE[@]}" config --quiet
"${COMPOSE[@]}" build api web
"${COMPOSE[@]}" run --rm migrate
"${COMPOSE[@]}" up -d api export-worker web

for attempt in $(seq 1 30); do
  if curl --fail --silent --show-error http://127.0.0.1:8088/api/health >/dev/null; then
    mkdir -p .deploy-state
    printf '%s\n' "$TARGET" > .deploy-state/active-commit
    printf 'Deployment healthy at commit %s\n' "$TARGET"
    exit 0
  fi
  sleep 2
done

printf 'Deployment did not become healthy. Inspect: docker compose -f deploy/compose.yaml logs --tail=100 api web export-worker\n' >&2
exit 1
