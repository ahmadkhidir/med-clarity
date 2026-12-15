#!/bin/sh
# Fill variables that are not supplied by the repository-root .env from .env.example's
# documented local placeholders. Existing environment values always win.

load_env_example_defaults() {
  example_file=${1:-/etc/medclarity/.env.example}
  [ -r "$example_file" ] || return 0

  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      '' | '#'*) continue ;;
    esac
    key=${line%%=*}
    value=${line#*=}
    case "$key" in
      '' | *[!A-Z0-9_]*) continue ;;
    esac
    eval "current=\${$key:-}"
    if [ -z "$current" ]; then
      export "$key=$value"
    fi
  done < "$example_file"
}
