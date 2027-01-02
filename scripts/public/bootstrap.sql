-- Dedicated demo database only. Run via initialize.py as its owner.
-- Create login roles in the same transaction before applying these grants.
DO $bootstrap$
BEGIN
    IF current_setting('server_version_num')::integer / 10000 NOT IN (17, 18) THEN
        RAISE EXCEPTION 'Expected PostgreSQL 17 or 18';
    END IF;
    IF EXISTS (
        SELECT FROM pg_roles r
        WHERE rolname IN ('risklens_public','risklens_migrator','risklens_writer','risklens_app')
        AND (rolsuper OR rolcreaterole OR rolcreatedb OR rolreplication OR rolbypassrls
             OR rolcanlogin <> (rolname <> 'risklens_app')
             OR EXISTS (SELECT FROM pg_auth_members m WHERE m.member = r.oid))
    ) THEN
        RAISE EXCEPTION 'Unexpected privileges or membership on demo roles';
    END IF;
    EXECUTE format('REVOKE ALL ON DATABASE %I FROM PUBLIC', current_database());
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO risklens_migrator, risklens_writer, risklens_public',
                   current_database());
    EXECUTE format('ALTER ROLE risklens_public IN DATABASE %I SET search_path = risklens_demo',
                   current_database());
    EXECUTE format('ALTER ROLE risklens_public IN DATABASE %I SET default_transaction_read_only = on',
                   current_database());
END
$bootstrap$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO risklens_migrator;
GRANT USAGE ON SCHEMA public TO risklens_writer;
CREATE SCHEMA IF NOT EXISTS risklens_demo;
REVOKE ALL ON SCHEMA risklens_demo FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA risklens_demo TO risklens_migrator;
GRANT USAGE ON SCHEMA risklens_demo TO risklens_public;
