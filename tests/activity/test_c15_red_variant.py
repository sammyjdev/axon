"""F0.4 red proof only: criterion 15, a root declared only in the identity file.

Throwaway. A recorded workspace under that root must be skipped; base ignores
the file and imports the session.
"""

from __future__ import annotations

from pathlib import Path

from axon.activity import importer


def test_c15_red_variant_workspace_under_file_declared_root(
    _identity_declared, tmp_path: Path
):
    root = tmp_path / "employer"
    (root / "repo").mkdir(parents=True)
    _identity_declared.write_text(
        _identity_declared.read_text(encoding="utf-8").replace('"none"', f"'{root.as_posix()}'"),
        encoding="utf-8",
    )

    reason = importer.import_skip_reason(
        path=tmp_path / "export.jsonl", workspaces=[str(root / "repo")], declared=None
    )

    assert reason == "restricted cwd"
