# dec-139: decision base for search and context - lexical V1 plus V2 package, no vectors for now

- Status: Accepted
- Date: 2026-12-07
- Relates to: dec-138 (stop code vectors; lesson search is Postgres full text), [RELIABILITY.md](../RELIABILITY.md)

## Decision

AXON is governed memory for coding agents, served over MCP, on a single Postgres, with capture that calls no model, and identity and partition closed by default. Until slice 4 is built, it holds only invented data: no customer or employer data, and no real data before slice 4.

- **Search and context.** Search is lexical (V1: full text per type, fused by reciprocal rank fusion). Context is a package built on that ranking within a token budget (V2). Both were measured in local proofs of concept on invented data; their code is not on `master` yet.
- **Vectors stay out until a new fact.** In the same proofs of concept (invented data, 2026-12-07), the best vector setup reached 28/40 in the top 5 at 100k items against a target of 32/40; an approximate nearest-neighbour index failed with the embedding model tried; and a hosted embedding API took 1.7 to 2.3 s at p95. A hosted embedding API is used only with invented data.
- **No ready-made memory tool is adopted.** AXON keeps its own store and search.
- **Order of the next ideas:** I-03 consolidation first (a PoC met 22 of 22 criteria on a local branch, invented data, 2026-12-07), then I-01 validity and conflict, then I-04 abstention (measured on development questions only).
- **Local, not cloud.** Production is Postgres plus the AXON HTTP service on a self-hosted server; cloud only if memory runs short after that server is measured.
- **Next steps, each with its own plan:** CI green; consolidation in the product; validity and conflict; protection and origin on writes (after slice 4); installation on the server.

The pieces, the five gates of "reliable enough" and the phases are in [RELIABILITY.md](../RELIABILITY.md).
