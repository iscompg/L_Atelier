-- L'Atelier database roles: a migration role that owns the schema, and an application role that can only read and write rows.
--
-- Run once per database as a superuser, with psql variables for the names:
--   psql -d latelier -v db=latelier -v schema=public -v migrator=latelier_migrator -v app=latelier_app -f deploy/postgres/roles.sql
-- Create the two login roles first, with passwords from your secret store (never commit them):
--   CREATE ROLE latelier_migrator LOGIN PASSWORD '...';
--   CREATE ROLE latelier_app LOGIN PASSWORD '...';
-- Then run migrations as the migration role (DB_USER=latelier_migrator alembic upgrade head), and start the API as the application role.
-- The script is idempotent. It changes ownership and privileges only; it reads, moves and deletes no row.

\set ON_ERROR_STOP on
BEGIN;

ALTER ROLE :"migrator" NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;
ALTER ROLE :"app" NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOREPLICATION;

-- pgvector must be installed by a superuser; migrations and the document index refer to public.vector.
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

-- Nobody but the two roles may connect, and nobody may create objects in public.
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"db" TO :"migrator", :"app";
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"migrator", :"app";

-- The migration role owns the application schema and everything in it. Extension objects keep their owner.
CREATE SCHEMA IF NOT EXISTS :"schema";
ALTER SCHEMA :"schema" OWNER TO :"migrator";
SELECT set_config('latelier.schema', :'schema', true), set_config('latelier.migrator', :'migrator', true), set_config('latelier.app', :'app', true);
DO $$
DECLARE
  target text := current_setting('latelier.schema');
  owner text := current_setting('latelier.migrator');
  item record;
BEGIN
  FOR item IN
    SELECT c.oid, c.relname, c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = target AND c.relkind IN ('r', 'p', 'v', 'm', 'S', 'f')
      AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype = 'e')
      AND NOT (c.relkind = 'S' AND EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype IN ('a', 'i')))
  LOOP
    EXECUTE format('ALTER %s %I.%I OWNER TO %I',
      CASE item.relkind WHEN 'v' THEN 'VIEW' WHEN 'm' THEN 'MATERIALIZED VIEW' WHEN 'S' THEN 'SEQUENCE' WHEN 'f' THEN 'FOREIGN TABLE' ELSE 'TABLE' END,
      target, item.relname, owner);
  END LOOP;
  FOR item IN
    SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = target AND NOT EXISTS (SELECT FROM pg_depend d WHERE d.classid = 'pg_proc'::regclass AND d.objid = p.oid AND d.deptype = 'e')
  LOOP
    EXECUTE format('ALTER ROUTINE %s OWNER TO %I', item.oid::regprocedure, owner);
  END LOOP;
END $$;

-- The application role reads and writes rows, and nothing else: no DDL, no TRUNCATE, no ownership, no migration history.
GRANT USAGE ON SCHEMA :"schema" TO :"app";
REVOKE CREATE ON SCHEMA :"schema" FROM :"app";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA :"schema" TO :"app";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA :"schema" TO :"app";
GRANT EXECUTE ON ALL ROUTINES IN SCHEMA :"schema" TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator" IN SCHEMA :"schema" GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator" IN SCHEMA :"schema" GRANT USAGE, SELECT ON SEQUENCES TO :"app";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator" IN SCHEMA :"schema" GRANT EXECUTE ON ROUTINES TO :"app";
-- alembic_version exists once migrations have run; the API reads it for diagnostics only. Run this script again after the first migration.
DO $$
BEGIN
  IF to_regclass(format('%I.alembic_version', current_setting('latelier.schema'))) IS NOT NULL THEN
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON %I.alembic_version FROM %I', current_setting('latelier.schema'), current_setting('latelier.app'));
  END IF;
  -- Platform administrators are created from a terminal as the migration role, never by the API; the audit log is append-only.
  IF to_regclass(format('%I.platform_admins', current_setting('latelier.schema'))) IS NOT NULL THEN
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON %I.platform_admins FROM %I', current_setting('latelier.schema'), current_setting('latelier.app'));
    EXECUTE format('REVOKE UPDATE, DELETE ON %I.platform_audit FROM %I', current_setting('latelier.schema'), current_setting('latelier.app'));
  END IF;
END $$;

-- Least privilege beyond the schema rules (Phase 10A.4, docs/security.md). Run after every migration, like the block above.
DO $$
DECLARE
  target text := current_setting('latelier.schema');
  app text := current_setting('latelier.app');
  item record;
BEGIN
  -- Restaurant tables are reached only through their filtering views, which run with the owner's rights.
  FOR item IN SELECT tablename FROM pg_tables WHERE schemaname = target AND tablename LIKE 'tenant\_%' LOOP
    EXECUTE format('REVOKE ALL ON %I.%I FROM %I', target, item.tablename, app);
  END LOOP;
  -- Shared reference data is read only; accounts, restaurants, invitations and requests are never deleted by the API.
  FOR item IN SELECT tablename FROM pg_tables WHERE schemaname = target
      AND tablename IN ('indian_dishes', 'indian_ingredients', 'indian_dish_ingredients') LOOP
    EXECUTE format('REVOKE INSERT, UPDATE, DELETE ON %I.%I FROM %I', target, item.tablename, app);
  END LOOP;
  FOR item IN SELECT tablename FROM pg_tables WHERE schemaname = target
      AND tablename IN ('users', 'restaurants', 'invitations', 'restaurant_requests') LOOP
    EXECUTE format('REVOKE DELETE ON %I.%I FROM %I', target, item.tablename, app);
  END LOOP;
END $$;

-- Each role finds the application schema first.
ALTER ROLE :"migrator" IN DATABASE :"db" SET search_path = :"schema", public;
ALTER ROLE :"app" IN DATABASE :"db" SET search_path = :"schema", public;

COMMIT;
