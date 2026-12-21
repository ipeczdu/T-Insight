#!/usr/bin/env bash
# Run backend unit + integration tests.
#
# Uses TEST_DATABASE_URL if set (e.g. the docker-compose Postgres:
#   TEST_DATABASE_URL=postgresql+psycopg://tinsight:tinsight@localhost:5432/tinsight_test).
# Otherwise starts a throwaway in-memory PostgreSQL (PGlite, needs Node.js/npx).
set -euo pipefail
cd "$(dirname "$0")/../backend"

if [[ -n "${TEST_DATABASE_URL:-}" ]]; then
  exec python -m pytest "$@"
fi

PORT="${PGLITE_PORT:-55432}"
npx --yes @electric-sql/pglite-socket@0.3 --port="$PORT" --max-connections=10 >/tmp/pglite.log 2>&1 &
PGPID=$!
trap 'kill $PGPID 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do
  (echo > /dev/tcp/127.0.0.1/"$PORT") 2>/dev/null && break
  sleep 0.5
done
export TEST_DATABASE_URL="postgresql+psycopg://postgres:postgres@127.0.0.1:${PORT}/postgres?sslmode=disable"
python -m pytest "$@"
