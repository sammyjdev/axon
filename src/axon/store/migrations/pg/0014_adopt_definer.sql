-- 0014_adopt_definer (Fase 4, S1, door 3): the adoption of legacy rows as one function of
-- the owner role. It only adds this function: no table, column or row changes, and it can
-- run again.
--
-- The app role cannot write `provenance.adoption`, so it cannot adopt anything. A person
-- adopts through `axon partition adopt-legacy`, which, WHERE `AXON_OWNER_ROLE` is set,
-- calls this function as the migrate role; `axon db migrate` gives EXECUTE to that login
-- role only (`grants.sql`), and nobody else holds it.
--
-- In one transaction: count the legacy rows of the scope per item table; with none, return
-- the counts and write nothing; otherwise insert the `provenance.adoption` row and set
-- `identity_partition` on those rows, which the guard of 0013 accepts in this transaction.
-- Returns the rows changed per table. The rules are those of `axon.store.adoption`.
-- Way back: `axon db way-back 0014`.

CREATE OR REPLACE FUNCTION provenance.adopt_legacy(
    p_partition text,
    p_project text,
    p_unscoped boolean,
    p_adoption_id uuid,
    p_os_user text,
    p_tty text
) RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, provenance, public
AS $f$
DECLARE
    -- Per item table, the SQL of the project a row belongs to; NULL: no project, so its
    -- rows are adopted only unscoped. The same map as `adoption.PROJECT_OF`.
    project_of jsonb := jsonb_build_object(
        'decisions', 'frontmatter->>''repo''',
        'adr', 'project',
        'sessions', 'repo',
        'session_memory', 'project',
        'session_note', 'project',
        'code_change', NULL,
        'failure_record', 'project',
        'outcome_record', 'project',
        'activity_sessions', 'project',
        'activity_events',
            '(SELECT s.project FROM public.activity_sessions s'
            ' WHERE s.session_id = activity_events.session_id)',
        'activity_evidence_links',
            '(SELECT s.project FROM public.activity_sessions s'
            ' WHERE s.session_id = activity_evidence_links.session_id)',
        'lessons', NULL);
    counts jsonb := '{}'::jsonb;
    changed jsonb := '{}'::jsonb;
    conditions jsonb := '{}'::jsonb;
    t text;
    expr text;
    cond text;
    n bigint;
    total bigint := 0;
BEGIN
    IF p_partition IS NULL OR p_partition NOT IN ('client', 'employer', 'personal') THEN
        RAISE EXCEPTION 'axon: adopt_legacy needs a known partition'
            USING ERRCODE = '22023', HINT = 'partition_unknown';
    END IF;
    IF (p_project IS NULL) = (NOT COALESCE(p_unscoped, false)) THEN
        RAISE EXCEPTION 'axon: adopt_legacy takes exactly one of a project or unscoped'
            USING ERRCODE = '22023', HINT = 'scope_invalid';
    END IF;
    FOR t IN SELECT jsonb_object_keys(project_of) LOOP
        IF to_regclass(format('public.%I', t)) IS NULL THEN
            CONTINUE;
        END IF;
        expr := project_of ->> t;
        IF p_project IS NULL THEN
            cond := CASE WHEN expr IS NULL THEN 'TRUE' ELSE expr || ' IS NULL' END;
        ELSIF expr IS NULL THEN
            counts := counts || jsonb_build_object(t, 0);
            CONTINUE;
        ELSE
            cond := expr || ' = $1';
        END IF;
        EXECUTE format(
            'SELECT count(*) FROM public.%I'
            ' WHERE identity_partition IS NULL AND origin_agent IS NULL AND %s', t, cond)
            INTO n USING p_project;
        counts := counts || jsonb_build_object(t, n);
        conditions := conditions || jsonb_build_object(t, cond);
        total := total + n;
    END LOOP;
    IF total = 0 THEN
        RETURN counts;
    END IF;
    INSERT INTO provenance.adoption
        (adoption_id, identity_partition, scope, counts, os_user, terminal)
    VALUES (
        replace(p_adoption_id::text, '-', ''),
        p_partition,
        CASE WHEN p_project IS NULL THEN 'unscoped' ELSE 'project:' || p_project END,
        counts,
        COALESCE(p_os_user, 'unknown'),
        COALESCE(p_tty, 'unknown'));
    FOR t IN SELECT jsonb_object_keys(counts) LOOP
        IF (counts ->> t)::bigint = 0 OR NOT conditions ? t THEN
            changed := changed || jsonb_build_object(t, 0);
            CONTINUE;
        END IF;
        EXECUTE format(
            'UPDATE public.%I SET identity_partition = $2'
            ' WHERE identity_partition IS NULL AND origin_agent IS NULL AND %s',
            t, conditions ->> t)
            USING p_project, p_partition;
        GET DIAGNOSTICS n = ROW_COUNT;
        changed := changed || jsonb_build_object(t, n);
    END LOOP;
    RETURN changed;
END
$f$;

REVOKE ALL ON FUNCTION provenance.adopt_legacy(text, text, boolean, uuid, text, text)
    FROM PUBLIC;
