#!/bin/sh
# Map the documented OBJECT_STORAGE_* variables onto the S3 server's MINIO_* configuration.
set -eu

. /usr/local/lib/medclarity/env.sh

load_env_example_defaults

: "${OBJECT_STORAGE_ACCESS_KEY:?OBJECT_STORAGE_ACCESS_KEY must be set in .env}"
: "${OBJECT_STORAGE_SECRET_KEY:?OBJECT_STORAGE_SECRET_KEY must be set in .env}"
: "${OBJECT_STORAGE_REGION:?OBJECT_STORAGE_REGION must be set in .env}"

export MINIO_ROOT_USER=$OBJECT_STORAGE_ACCESS_KEY
export MINIO_ROOT_PASSWORD=$OBJECT_STORAGE_SECRET_KEY
export MINIO_SITE_REGION=$OBJECT_STORAGE_REGION

exec /usr/bin/docker-entrypoint.sh server /data --address ':9000' --console-address ':9001'
