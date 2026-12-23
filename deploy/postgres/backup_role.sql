-- L'Atelier backup role: reads every row for pg_dump and creates only its own restore-test databases. It cannot change data or schema.
--
-- Run as a superuser in each database the role backs up, after roles.sql (Phase 10A.6, docs/operations.md, "Scheduled backups"):
--   psql -d latelier_arora -v db=latelier_arora -v backup=latelier_backup -v migrator=latelier_migrator -f deploy/postgres/backup_role.sql
-- Add -v template=latelier_restore_template once, to prepare the template the restore test copies (pgvector is not a trusted
-- extension, so a role that is not a superuser cannot create it in a new database).
-- Create the login role first, with a SCRAM password from your secret store (never commit it):
--   CREATE ROLE latelier_backup LOGIN PASSWORD '...';
-- The script is idempotent. It changes privileges only; it reads, moves and deletes no row.
\set ON_ERROR_STOP on

-- BYPASSRLS: a backup must hold every restaurant's rows, and pg_dump refuses to dump a table that row-level security would filter.
-- CREATEDB: the restore test creates NAME_restore_STAMP and drops it. pg_hba.conf limits where the role may connect.
ALTER ROLE :"backup" NOSUPERUSER NOCREATEROLE NOREPLICATION NOINHERIT BYPASSRLS CREATEDB;
GRANT CONNECT ON DATABASE :"db" TO :"backup";
GRANT USAGE ON SCHEMA public TO :"backup";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"backup";
GRANT SELECT ON ALL SEQUENCES IN SCHEMA public TO :"backup";
-- Tables the migration role creates later (migrations, the document index) are readable too.
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator" IN SCHEMA public GRANT SELECT ON TABLES TO :"backup";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator" IN SCHEMA public GRANT SELECT ON SEQUENCES TO :"backup";

\if :{?template}
SELECT NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'template' AND datistemplate) AS template_missing \gset
\if :template_missing
SELECT format('CREATE DATABASE %I', :'template') WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'template') \gexec
\connect :"template"
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;
\connect postgres
-- A template nobody connects to: CREATE DATABASE ... TEMPLATE copies it without a connection.
SELECT format('ALTER DATABASE %I WITH IS_TEMPLATE true ALLOW_CONNECTIONS false', :'template') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'template') \gexec
\endif
\endif
