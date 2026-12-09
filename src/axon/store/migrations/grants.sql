-- grants.sql (Fase 4, S1, crit 3): what the app role of the service may do, and nothing
-- more. Applied by `axon db migrate` as the owner role, after the migrations, only WHERE
-- `AXON_APP_ROLE` is set; every statement can run again. `__APP_ROLE__` and
-- `__LOGIN_ROLE__` are replaced by checked role names (`pg_migrations.grants_sql`).
--
-- The app role owns nothing and gets no TRUNCATE, REFERENCES, TRIGGER, CREATE or
-- membership: it cannot drop or disable the guard, change a partition or an origin, or
-- write an adoption row.

DO $grants$
DECLARE
    r record;
BEGIN
    FOR r IN
        SELECT schemaname, tablename FROM pg_tables
         WHERE schemaname IN ('public', 'consolidation')
           AND NOT (schemaname = 'public' AND tablename = 'schema_version')
    LOOP
        EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I.%I TO %I',
                       r.schemaname, r.tablename, '__APP_ROLE__');
    END LOOP;
END
$grants$;

GRANT SELECT ON public.schema_version TO "__APP_ROLE__";
GRANT SELECT ON provenance.adoption, provenance.applied TO "__APP_ROLE__";
GRANT INSERT, SELECT ON provenance.process_session TO "__APP_ROLE__";

GRANT USAGE ON SCHEMA public, consolidation, provenance TO "__APP_ROLE__";
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public, consolidation, provenance
    TO "__APP_ROLE__";

REVOKE ALL ON FUNCTION provenance.adopt_legacy(text, text, boolean, uuid, text, text)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION provenance.adopt_legacy(text, text, boolean, uuid, text, text)
    TO "__LOGIN_ROLE__";
