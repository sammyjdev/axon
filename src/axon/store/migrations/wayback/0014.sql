-- 0014: the way back of 0014_adopt_definer (Fase 4, crit 6). It drops the adoption function
-- and the row that says 0014 is applied, in one transaction. No table or row changes.
DROP FUNCTION IF EXISTS provenance.adopt_legacy(text, text, boolean, uuid, text, text);
DELETE FROM public.schema_version WHERE version = '0014_adopt_definer';
