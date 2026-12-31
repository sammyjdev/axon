# dec-140: a memory is stored whole up to 2000 characters, and the recall order of a long one

- Status: Accepted
- Date: 2026-12-29
- Relates to: dec-139 (search and context decision base); chain 20261228-axon-analise,
  AD-001 to AD-004

## Decision

An agent memory is stored whole, as received, up to `AXON_MEMORY_MAX_CHARS` characters
(Python `len`; default 2000, accepted 250 to 2000). A longer text is refused whole with
`text_too_long`; a text with a secret of a known shape is refused whole with
`secret_detected` (`axon.store.secret_filter`). Nothing is cut without a word. `body`
holds the whole text and the frontmatter `summary` its first 250 characters. No migration:
`body` was always text of any length, and the code before this change reads it whole, so
going back is reverting the code.

The recall order is fixed here, before the set that judges it exists:

- Head order (the fallback): a memory's score is C, the distinct query words of 3+
  characters in its origin mark plus its first 250 characters. A memory sharing a word
  anywhere in its text stays in the list; one that matches only past character 250 has
  score 0 and comes after the others.
- Window rule (the target): the score is `max(C, J - 1)`, where J is the largest number of
  distinct query words inside one 250-character window of the folded text. A text of up to
  250 characters has J = C, so short memories keep today's order. A memory with at least
  one shared word anywhere stays in the list.
- Ties, as before: newer first, then id.

A query of 4 words, all together near character 1500 and none at the start, scores 3, ahead
of a short memory with 2; the same 4 words spread one every 500 characters score at most 1.

## Why

Before this change `axon_remember` cut the text at 250 characters without a word, while the
import stored it whole. A cut fact is lost; a refused one comes back to the agent as a code
it can act on. Counting only the head keeps the order of every memory up to 250 characters
identical; `J - 1` lets a dense passage deep in a long text rank, but never ahead of a head
match with the same count.

## Refused

- A limit inside the database (a CHECK constraint): it needs a migration and fails without a
  closed code.
- Ranking on the whole text: a long memory would win on word count alone and push short
  ones down.
- Changing `axon.activity.sanitize` instead of a new filter: it masks activity records and
  may overreach; a memory filter must rarely refuse plain text.

S3 ships the window rule in `axon.store.memory.rank`; the ruler keeps both orders frozen
as the candidates `cabeca` and `cabeca-janela` (`benchmarks/recall/candidates.py`).

## Measured gate

If the window rule fails its final proof on the unseen long set, it is removed and the head
order stays, in one commit, with no second try.
