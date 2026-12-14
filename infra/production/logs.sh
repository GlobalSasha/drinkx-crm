#!/usr/bin/env bash
# Quick log viewer for the DrinkX CRM prod stack (run on the server).
#
# Logs are JSON lines, available two ways:
#   - docker stdout (rotated 10MB×5)  → this script reads these
#   - /app/logs/app-<service>.log     → read by GET /api/admin/logs (for agents)
#
# Usage:
#   ./logs.sh errors [service] [since]   # errors/tracebacks (default: all, 1h)
#   ./logs.sh tail   <service>           # live tail (api|worker|beat|web|...)
#   ./logs.sh digest [since]             # counts by level
set -euo pipefail
cd "$(dirname "$0")"
# Same env file deploy.sh picks: shared/.env of the deploy root (release trees
# live in <root>/releases/<sha>/), else the legacy in-place file. Without it
# compose cannot interpolate POSTGRES_PASSWORD and refuses to run.
here="$(pwd -P)"
root="$(cd ../.. && pwd -P)"
if [ "$(basename "$(dirname "$root")")" = "releases" ]; then
  root="$(cd "$root/../.." && pwd -P)"
fi
ENV_FILE=""
for candidate in "${DRINKX_ENV_FILE:-}" "$root/shared/.env" "$root/infra/production/.env" "$here/.env"; do
  if [ -n "$candidate" ] && [ -f "$candidate" ]; then ENV_FILE="$candidate"; break; fi
done
DC=(docker compose ${ENV_FILE:+--env-file "$ENV_FILE"})

cmd="${1:-errors}"; shift || true
case "$cmd" in
  errors)
    svc="${1:-}"; since="${2:-1h}"
    echo "== errors (last $since)${svc:+ · service=$svc} =="
    "${DC[@]}" logs --since "$since" --no-log-prefix ${svc:+"$svc"} 2>/dev/null \
      | grep -iE '"level": ?"(error|critical)"|traceback|exception' \
      || echo "(ошибок не найдено)"
    ;;
  tail)
    svc="${1:?usage: logs.sh tail <service>}"
    "${DC[@]}" logs -f --tail 100 "$svc"
    ;;
  digest)
    since="${1:-1h}"
    echo "== digest (last $since) · строк по уровням =="
    "${DC[@]}" logs --since "$since" 2>/dev/null \
      | grep -oE '"level": ?"[a-z]+"' | sort | uniq -c | sort -rn \
      || echo "(пусто)"
    ;;
  *)
    echo "usage: logs.sh [errors [service] [since] | tail <service> | digest [since]]"
    exit 1
    ;;
esac
