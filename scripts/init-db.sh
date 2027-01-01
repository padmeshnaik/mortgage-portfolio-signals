#!/bin/sh
# Sourced by the official image for an empty cluster only.
psql -X -q -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv migrator MIGRATOR_PASSWORD
\getenv writer WRITER_PASSWORD
\getenv reader APP_PASSWORD
\getenv db POSTGRES_DB
BEGIN;
CREATE ROLE risklens_migrator LOGIN PASSWORD :'migrator';
CREATE ROLE risklens_writer LOGIN PASSWORD :'writer';
CREATE ROLE risklens_app LOGIN PASSWORD :'reader';
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO risklens_migrator, risklens_writer, risklens_app;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CREATE ON SCHEMA public TO risklens_migrator;
COMMIT;
SQL
