#!/bin/sh
# Start PostgreSQL using the role and password from DATABASE_URL. The application database is
# created by the postgres-init one-shot service so every `up` path is explicit and idempotent.
set -eu

. /usr/local/lib/medclarity/env.sh
. /usr/local/lib/medclarity/database-url.sh

load_env_example_defaults
parse_database_url

export POSTGRES_USER=$MEDCLARITY_DB_USER
export POSTGRES_PASSWORD=$MEDCLARITY_DB_PASSWORD
export POSTGRES_DB=postgres

exec /usr/local/bin/docker-entrypoint.sh postgres
