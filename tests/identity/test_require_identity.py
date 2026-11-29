"""What makes a declaration invalid, and the refusal contract (F0.4 criteria 6, 13)."""

from __future__ import annotations

import pytest

from axon.identity import IdentityMissingError, require_identity

_VALID = (
    'version = 1\nstore = "default"\ndeclared_at = "2026-01-01T00:00:00Z"\n\n'
    '[gates]\nrestricted_root = "none"\nwork_projects = []\n'
)


def _refused() -> IdentityMissingError:
    with pytest.raises(IdentityMissingError) as refused:
        require_identity(record=False)
    return refused.value


def test_a_valid_file_is_accepted(_identity_declared):
    require_identity(record=False)


def test_missing_file(no_identity):
    refused = _refused()

    assert refused.code == "identity_missing"
    assert str(refused) == (
        f"capture refused: no identity declaration at {no_identity} (identity_missing). "
        "Run: axon bootstrap --identity"
    )


@pytest.mark.parametrize(
    "old,new,detail",
    [
        ("version = 1", "version = ", "unparseable TOML"),
        ("version = 1", "version = 2", "version must be 1"),
        ('store = "default"', 'store = "other"', 'store must be "default" until F2.1'),
        (
            'restricted_root = "none"',
            "restricted_root = 1",
            'restricted_root must be "none" or an absolute path',
        ),
        (
            "work_projects = []",
            'work_projects = "a"',
            "work_projects must be a list of non-empty names",
        ),
        (
            "work_projects = []",
            'work_projects = [""]',
            "work_projects must be a list of non-empty names",
        ),
        (
            'restricted_root = "none"',
            'restricted_root = "src"',
            'restricted_root must be "none" or an absolute path',
        ),
        (
            'restricted_root = "none"\n',
            "",
            'restricted_root must be "none" or an absolute path',
        ),
    ],
)
def test_invalid_identity_files(_identity_declared, old, new, detail):
    _identity_declared.write_text(_VALID.replace(old, new), encoding="utf-8")

    refused = _refused()

    assert refused.code == "identity_invalid"
    assert refused.detail.startswith(detail)


def test_store_other_than_default_is_invalid(_identity_declared):
    _identity_declared.write_text(
        _VALID.replace('"default"', '"personal"'), encoding="utf-8"
    )

    refused = _refused()

    assert (refused.code, refused.detail) == (
        "identity_invalid",
        'store must be "default" until F2.1',
    )


@pytest.mark.parametrize("make", ["directory", "bytes"])
def test_an_unreadable_file_is_invalid(_identity_declared, make):
    _identity_declared.unlink()
    if make == "directory":
        _identity_declared.mkdir()
    else:
        _identity_declared.write_bytes(b"\xff\xfe\x00")

    assert _refused().code == "identity_invalid"
