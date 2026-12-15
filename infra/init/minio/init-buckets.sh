#!/bin/sh
# Idempotently create the audio and photo buckets named in .env on the local S3 server.
set -eu

. /usr/local/lib/medclarity/env.sh

load_env_example_defaults

: "${OBJECT_STORAGE_ACCESS_KEY:?OBJECT_STORAGE_ACCESS_KEY must be set in .env}"
: "${OBJECT_STORAGE_SECRET_KEY:?OBJECT_STORAGE_SECRET_KEY must be set in .env}"
: "${OBJECT_STORAGE_BUCKET_AUDIO:?OBJECT_STORAGE_BUCKET_AUDIO must be set in .env}"
: "${OBJECT_STORAGE_BUCKET_PHOTOS:?OBJECT_STORAGE_BUCKET_PHOTOS must be set in .env}"

endpoint=${MINIO_INTERNAL_ENDPOINT:-http://minio:9000}
alias_name=medclarity-local

attempt=0
until mc alias set "$alias_name" "$endpoint" "$OBJECT_STORAGE_ACCESS_KEY" \
  "$OBJECT_STORAGE_SECRET_KEY" --api s3v4 >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 30 ]; then
    echo "minio-init: object storage did not accept the configured credentials" >&2
    exit 1
  fi
  sleep 1
done

for bucket in "$OBJECT_STORAGE_BUCKET_AUDIO" "$OBJECT_STORAGE_BUCKET_PHOTOS"; do
  mc mb --ignore-existing "$alias_name/$bucket" >/dev/null
done
