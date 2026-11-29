"""F0.4 red proof only: criterion 16 without pinning `importer.RESTRICTED_ROOT`.

The pinned test sets it to None, which the base importer cannot handle. Same
arrangement and assertion otherwise; the pinned test is unchanged.
"""

from __future__ import annotations

from pathlib import Path

from axon.activity import importer


def test_c16_red_variant_unknown_workspace_skipped_with_file_gate(
    _identity_declared, tmp_path: Path
):
    (tmp_path / "employer").mkdir()
    _identity_declared.write_text(
        _identity_declared.read_text(encoding="utf-8").replace(
            '"none"', f"'{(tmp_path / 'employer').as_posix()}'"
        ),
        encoding="utf-8",
    )

    reason = importer.import_skip_reason(
        path=tmp_path / "export.jsonl", workspaces=[None], declared=None
    )

    assert reason == "unknown workspace"
