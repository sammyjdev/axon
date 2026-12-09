"""`axon seed-lessons` on an adopted legacy lesson (Fase 3; review F2).

A legacy lesson is read-only and every read marks it `[origin unknown]`. The seed
reads it by its source and then must not try to rewrite it: the guard would refuse
(`legacy_read_only`) and stop the whole seed. It skips it and says why.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from axon import provenance
from axon.lessons.seed import corpus_entry_to_lesson_kwargs, load_corpus, seed_corpus
from axon.models.lesson import LessonRecord

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "lessons" / "agent-errors.json"


class _Store:
    """The legacy lessons as `get_by_source` delivers them: marked."""

    def __init__(self, changed: bool) -> None:
        self.rows = {}
        for entry in load_corpus(FIXTURE)[:2]:
            kwargs = corpus_entry_to_lesson_kwargs(entry, FIXTURE)
            mistake = kwargs["mistake"] + (" (older)" if changed else "")
            kwargs["mistake"] = f"{provenance.ORIGIN_UNKNOWN} {mistake}"
            self.rows[kwargs["source"]] = LessonRecord(**kwargs)
        self.updates = 0

    async def get_by_source(self, source: str):
        return self.rows.get(source)

    async def update(self, record) -> None:
        self.updates += 1
        raise provenance.ScopeRefused(provenance.LEGACY_READ_ONLY, "a legacy row is read-only")


def _seed(store: _Store, tmp_path: Path) -> list[str]:
    corpus = tmp_path / FIXTURE.name
    data = FIXTURE.read_text(encoding="utf-8")
    import json

    parsed = json.loads(data)
    parsed["lessons"] = parsed["lessons"][:2]
    corpus.write_text(json.dumps(parsed), encoding="utf-8")

    async def record(**_):
        raise AssertionError("an existing lesson is never recorded again")

    return asyncio.run(seed_corpus(corpus, record, store=store))


def test_an_adopted_legacy_lesson_is_skipped_unchanged_or_not(tmp_path: Path):
    for changed in (False, True):
        store = _Store(changed)
        results = _seed(store, tmp_path)
        assert store.updates == 0
        assert len(results) == 2
        assert all("read-only" in line and "skipped" in line for line in results), results
