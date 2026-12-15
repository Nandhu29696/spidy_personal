#!/bin/sh
# Runs once, when the database volume is empty. Creates the role SPIDY connects as:
# it owns its database (migration 0018 sets the search_path, which needs the owner)
# but is NOT a superuser, because a superuser bypasses row-level security.
set -eu
psql -v ON_ERROR_STOP=1 --username postgres --dbname postgres \
     -v pw="$SPIDY_DB_PASSWORD" <<'SQL'
CREATE ROLE spidy LOGIN PASSWORD :'pw' NOSUPERUSER NOCREATEDB NOBYPASSRLS;
CREATE DATABASE spidy_personal OWNER spidy;
\connect spidy_personal
-- pgvector for ai.item_embeddings (migration 0026); creating it needs a superuser, so it is done here.
CREATE EXTENSION IF NOT EXISTS vector;
SQL
