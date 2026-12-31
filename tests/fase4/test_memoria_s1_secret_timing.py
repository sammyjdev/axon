"""Chain 20261228-axon-analise, review 6540693060 F1: the secret filter must not take
quadratic time. A write longer than the scan cap (4x the 2,000 default) is refused with
`text_too_long` before the filter runs, and inside the cap no pattern takes more than a
short, bounded time on text built to make an unbounded regex backtrack.

Every input is FAKE and built here by repetition: no secret-shaped literal sits in this
file (crit 7)."""

from __future__ import annotations

import time

import pytest

from axon.store import memory as memory_mod
from axon.store import secret_filter
from axon.store.memory import MemoryError

CAP = memory_mod.SCAN_MAX_CHARS if hasattr(memory_mod, "SCAN_MAX_CHARS") else 8000

# Each one is a run the old patterns walked again from every start: label (`a_a_...`),
# url (`a+a+...` with no `://`), openai (`sk-sk-...`), bearer and the lookaheads.
ADVERSARIAL = {
    "label": "a_" * (CAP // 2),
    "label_digits": "a1_" * (CAP // 3),
    "url": "a" * CAP,
    "url_scheme": "a://" * (CAP // 4),
    "openai": "sk-" * (CAP // 3),
    "bearer": "bearer " + "a" * (CAP - 7),
    "value": "token: " + "a" * (CAP - 7),
    "stripe": "sk_live_" * (CAP // 8),
}


def _seconds(fn, *args) -> float:
    start = time.perf_counter()
    fn(*args)
    return time.perf_counter() - start


def test_the_scan_cap_is_four_times_the_default_limit():
    assert memory_mod.SCAN_MAX_CHARS == 4 * memory_mod.MEMORY_MAX_CHARS_DEFAULT


@pytest.mark.parametrize("name", sorted(ADVERSARIAL))
def test_the_filter_stays_fast_at_the_cap(name):
    text = ADVERSARIAL[name]
    assert len(text) <= CAP
    # the old patterns took about 0.5 s on `a_` x 4,000 and seconds above it; bounded ones
    # stay far below this ceiling on any machine.
    assert _seconds(secret_filter.has_secret, text) < 0.25


def test_text_above_the_cap_is_too_long_before_the_filter(monkeypatch):
    called = []
    monkeypatch.setattr(secret_filter, "has_secret", lambda t: called.append(t) or True)
    text = "a_" * 10_000  # 20,000 characters: the review's 3.6 s case
    with pytest.raises(MemoryError) as err:
        memory_mod._check_write(text)
    assert err.value.code == "text_too_long"
    assert called == []


def test_a_secret_inside_the_cap_but_over_the_limit_is_still_secret_detected():
    # crit 2: a secret at character 2,100 of a 2,500 text is `secret_detected`
    value = "Ab3x" + "Yz99"
    text = "x " * 1050 + "senha: " + value + " " + "y" * (2500 - 2100 - 7 - len(value) - 1)
    with pytest.raises(MemoryError) as err:
        memory_mod._check_write(text)
    assert err.value.code == "secret_detected"


def test_the_review_case_20k_is_refused_fast():
    assert _seconds(_refused, "a_" * 10_000) < 0.05


def _refused(text: str) -> None:
    with pytest.raises(MemoryError):
        memory_mod._check_write(text)
