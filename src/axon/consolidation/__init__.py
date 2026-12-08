"""I-03: consolidation of exact duplicate decisions in a separate area (migration 0012).

The origin, ``public.decisions``, is only read: every consolidation transaction runs
``SET LOCAL axon.consolidating = 'on'``, and the guard triggers of 0012 refuse any
write to it there with SQLSTATE 42501. No LLM, no network.
"""
