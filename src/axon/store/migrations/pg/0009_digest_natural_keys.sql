-- 0009_digest_natural_keys (F1.1a): the content keys of session_note and of a keyless
-- session_memory move from md5() expressions to stored sha256 digests, which every
-- backend can hold. The digest is the lowercase hex sha256 of the UTF-8 text; the code
-- computes it in Python, this file backfills the same value for the rows already here.
--
-- One-way for older writers: code before this file targets the md5() indexes and writes
-- no digest, so it cannot save a note or a keyless memory once this is applied. The way
-- back, tested: docs/storage.md, "Code downgrade after 0009".

ALTER TABLE session_note ADD COLUMN IF NOT EXISTS body_digest text;
UPDATE session_note
   SET body_digest = encode(sha256(convert_to(body, 'UTF8')), 'hex')
 WHERE body_digest IS NULL;
ALTER TABLE session_note ALTER COLUMN body_digest SET NOT NULL;

ALTER TABLE session_memory ADD COLUMN IF NOT EXISTS summary_digest text;
UPDATE session_memory
   SET summary_digest = encode(sha256(convert_to(summary, 'UTF8')), 'hex')
 WHERE summary_digest IS NULL;
ALTER TABLE session_memory ALTER COLUMN summary_digest SET NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_session_note_digest
    ON session_note (project, body_digest, created_at);
-- Still only for rows without a session id (0008): a keyed row has its own key.
CREATE UNIQUE INDEX IF NOT EXISTS uq_session_memory_digest
    ON session_memory (project, summary_digest, raw_turns, created_at)
    WHERE session_id IS NULL;

DROP INDEX IF EXISTS uq_session_note_natural;
DROP INDEX IF EXISTS uq_session_memory_natural;
