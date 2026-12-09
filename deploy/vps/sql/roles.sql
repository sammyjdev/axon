-- roles.sql (Fase 4, Landing door 2): the three roles of the AXON store, idempotent.
-- axon_owner owns everything and cannot log in; axon_migrate acts as the owner only after
-- SET ROLE; axon_app has DML only (grants.sql, at migrate time). No role has a password:
-- logins are by peer, through pg_ident.conf.
DO $roles$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'axon_owner') THEN
        CREATE ROLE axon_owner NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'axon_migrate') THEN
        CREATE ROLE axon_migrate LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'axon_app') THEN
        CREATE ROLE axon_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
    END IF;
END
$roles$;

ALTER ROLE axon_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD NULL;
ALTER ROLE axon_migrate LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD NULL;
ALTER ROLE axon_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD NULL;
ALTER ROLE axon_app SET statement_timeout = '10s';

DO $member$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_auth_members m
          JOIN pg_roles r ON r.oid = m.roleid
          JOIN pg_roles u ON u.oid = m.member
         WHERE r.rolname = 'axon_owner' AND u.rolname = 'axon_migrate'
           AND NOT m.inherit_option AND m.set_option
    ) THEN
        GRANT axon_owner TO axon_migrate WITH INHERIT FALSE, SET TRUE;
    END IF;
END
$member$;
