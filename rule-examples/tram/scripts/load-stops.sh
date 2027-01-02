#!/usr/bin/env bash
# Load the stops into the database. Only the role `office` may write them; psql answers
# any other role with "permission denied for table stops".
set -euo pipefail

psql "$DATABASE_URL" --quiet --set ON_ERROR_STOP=1 --file "$(dirname "$0")/../stops.sql"
