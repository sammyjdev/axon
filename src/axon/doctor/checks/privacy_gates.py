"""Fail while a privacy gate is not configured.

Each gate comes from its variable, else from the identity file. Capture refuses
without a restricted_root; without work_projects, ADRs need ctx="work".
"""

from __future__ import annotations

from axon.doctor import CheckResult, CheckStatus
from axon.identity import displayed_identity_path, resolve_gates


def check_restricted_root() -> CheckResult:
    gates = resolve_gates()
    if gates.restricted_configured:
        value = gates.restricted_root
        return CheckResult(
            name="privacy.restricted_root",
            status=CheckStatus.OK,
            detail="restricted_root: none (declared)"
            if value == "none"
            else f"restricted_root: {value}",
        )
    return CheckResult(
        name="privacy.restricted_root",
        status=CheckStatus.FAIL,
        detail=(
            "restricted_root not configured: set AXON_RESTRICTED_ROOT to an existing "
            f'directory, or declare it in {displayed_identity_path()} (a path or "none")'
        ),
    )


def check_work_projects() -> CheckResult:
    # configured, not non-empty: a declared [] is a valid answer
    names = resolve_gates().work_projects
    if names is not None:
        return CheckResult(
            name="privacy.work_projects",
            status=CheckStatus.OK,
            detail=f"work_projects: {len(names)} project(s)",
        )
    return CheckResult(
        name="privacy.work_projects",
        status=CheckStatus.FAIL,
        detail=(
            "work_projects not configured: set AXON_WORK_PROJECTS, or declare it in "
            f"{displayed_identity_path()} (a list, [] for none)"
        ),
    )
