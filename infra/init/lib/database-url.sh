#!/bin/sh
# Parse the documented DATABASE_URL (`postgresql+psycopg://user:password@host:port/database`)
# into the user, password, and database name needed by PostgreSQL bootstrap containers.

parse_database_url() {
  url=${1:-${DATABASE_URL:-}}
  if [ -z "$url" ]; then
    echo "DATABASE_URL is required; copy .env.example to .env and set DATABASE_URL" >&2
    exit 1
  fi

  scheme=${url%%://*}
  case "$scheme" in
    postgres | postgresql | postgresql+psycopg | postgresql+psycopg2) ;;
    *)
      echo "DATABASE_URL must use a PostgreSQL scheme" >&2
      exit 1
      ;;
  esac

  remainder=${url#*://}
  case "$remainder" in
    *@*) ;;
    *)
      echo "DATABASE_URL must include user and password credentials" >&2
      exit 1
      ;;
  esac

  userinfo=${remainder%%@*}
  hostpath=${remainder#*@}
  case "$userinfo" in
    *:*) ;;
    *)
      echo "DATABASE_URL must include both user and password" >&2
      exit 1
      ;;
  esac

  user=${userinfo%%:*}
  password=${userinfo#*:}
  database=${hostpath#*/}
  database=${database%%\?*}

  if [ -z "$user" ] || [ -z "$password" ] || [ -z "$database" ] || [ "$database" = "$hostpath" ]; then
    echo "DATABASE_URL must include user, password, and database name" >&2
    exit 1
  fi

  MEDCLARITY_DB_USER=$user
  MEDCLARITY_DB_PASSWORD=$password
  MEDCLARITY_DB_NAME=$database
  export MEDCLARITY_DB_USER MEDCLARITY_DB_PASSWORD MEDCLARITY_DB_NAME
}
