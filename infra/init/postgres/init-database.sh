#!/bin/sh
# Idempotently create the application database named by DATABASE_URL. Runs as a one-shot Compose
# service after PostgreSQL is healthy; re-running against an existing database is a no-op.
set -eu

. /usr/local/lib/medclarity/env.sh
. /usr/local/lib/medclarity/database-url.sh

load_env_example_defaults
parse_database_url

export PGHOST=${POSTGRES_HOST:-postgres}
export PGPORT=${POSTGRES_PORT:-5432}
export PGUSER=$MEDCLARITY_DB_USER
export PGPASSWORD=$MEDCLARITY_DB_PASSWORD
export PGDATABASE=postgres

attempt=0
until psql --no-psqlrc --set=ON_ERROR_STOP=1 --command 'SELECT 1' >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 30 ]; then
    echo "postgres-init: PostgreSQL did not become reachable" >&2
    exit 1
  fi
  sleep 1
done

exists=$(
  psql --no-psqlrc --set=ON_ERROR_STOP=1 --tuples-only --no-align \
    --dbname postgres --variable dbname="$MEDCLARITY_DB_NAME" <<'SQL'
SELECT 1 FROM pg_database WHERE datname = :'dbname';
SQL
)
exists=$(printf '%s' "$exists" | tr -d '[:space:]')

if [ "$exists" != "1" ]; then
  psql --no-psqlrc --set=ON_ERROR_STOP=1 --dbname postgres \
    --variable dbname="$MEDCLARITY_DB_NAME" --variable owner="$MEDCLARITY_DB_USER" <<'SQL'
CREATE DATABASE :"dbname" OWNER :"owner";
SQL
fi
