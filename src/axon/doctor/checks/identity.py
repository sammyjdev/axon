"""Fail while this machine has no valid identity declaration (F0.4)."""

from __future__ import annotations

from axon.doctor import CheckResult, CheckStatus
from axon.identity import IdentityMissingError, displayed_identity_path, load_identity


def check_identity() -> CheckResult:
    path = displayed_identity_path()
    try:
        load_identity()
    except IdentityMissingError as exc:
        if exc.code == "identity_missing":
            detail, command = f"no identity declaration at {path}", "axon bootstrap --identity"
        else:
            detail = f"invalid identity at {path}: {exc.detail}"
            command = "axon bootstrap --identity --replace"
        return CheckResult(
            name="capture.identity",
            status=CheckStatus.FAIL,
            detail=detail,
            suggestion=f"Run: {command}",
        )
    return CheckResult(
        name="capture.identity",
        status=CheckStatus.OK,
        detail=f"declared: store default ({path})",
    )
