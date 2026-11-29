"""The job that proves F0.4b criterion 29 cannot be weakened in the workflow unseen.

It guards the workflow text only: a pull request that changes both this test and
the workflow is left to review.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

_REPO = Path(__file__).resolve().parents[2]
_CI = _REPO / ".github" / "workflows" / "ci.yml"
_JOB = "mount-containment-native"
_MODULE = "tests/identity/test_mount_containment_linux.py"
_IDS = {
    f"{_MODULE}::test_bind_alias_denies_each_surface",
    f"{_MODULE}::test_nested_alias_and_reverse_root",
    f"{_MODULE}::test_disjoint_same_mount_control",
}
_ID = re.compile(re.escape(_MODULE) + r"::\w+")
_WHOLE_SUITE = re.compile(r"python3? -m pytest(?! tests/)")
_WHERE = ("if", "continue-on-error", "needs")
_ACTIONS = ["actions/checkout@v4", "actions/setup-python@v5"]
# The only privileged step, pinned whole: a change to it needs a change here.
_SETUP_RUN = """\
find /etc/apparmor.d -iname '*unshare*'
cat /proc/sys/kernel/apparmor_restrict_unprivileged_userns
cat > "$RUNNER_TEMP/unshare.apparmor" <<'PROFILE'
abi <abi/4.0>,
include <tunables/global>

profile unshare /usr/bin/unshare flags=(unconfined) {
  userns,
}
PROFILE
sudo apparmor_parser --replace "$RUNNER_TEMP/unshare.apparmor"
"""


def problems(workflow: dict[Any, Any]) -> list[str]:
    jobs = workflow["jobs"]
    job = jobs.get(_JOB)
    if job is None:
        return [f"no job {_JOB}"]
    found: list[str] = []

    def require(held: bool, problem: str) -> None:
        if not held:
            found.append(problem)

    require(job.get("name") == _JOB, "the check name is not the job id")
    require(job.get("runs-on") == "ubuntu-26.04", "runs-on is not ubuntu-26.04")
    require(not any(key in job for key in _WHERE), "the job has if, continue-on-error or needs")
    require("strategy" not in job, "the job is a matrix")
    require(job.get("permissions") == {"contents": "read"}, "permissions are not contents: read")

    steps = job.get("steps", [])
    runs = [step.get("run", "") for step in steps]
    for step in steps:
        require(not any(key in step for key in _WHERE), f"a step is conditional: {step}")
    for run in runs:
        require("||" not in run and "set +e" not in run, f"a step hides a failure: {run}")
    require(
        [run for run in runs if "sudo" in run] == [_SETUP_RUN],
        "the only step with sudo is not the pinned profile load",
    )
    require("container" not in job, "the job runs in a container")
    require(
        "defaults" not in job and "defaults" not in workflow
        and not any("shell" in step for step in steps),
        "the default shell, which stops on an error, is replaced",
    )
    require(
        [step["uses"] for step in steps if "uses" in step] == _ACTIONS,
        "the job runs another action than checkout and setup-python",
    )
    checkouts = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout@")]
    require(
        all(s.get("with", {}).get("persist-credentials") is False for s in checkouts),
        "checkout keeps its credentials",
    )

    tests = [run for run in runs if "-m pytest" in run]
    require(len(tests) == 1 and "--junitxml" in tests[0], "the tests do not run once with XML")
    require({i for run in tests for i in _ID.findall(run)} == _IDS, "other tests than the three")
    require("--deselect" not in "".join(tests), "the job deselects a test")
    require(
        bool(runs) and all(
            needed in runs[-1]
            for needed in ('"tests": 3', '"failures": 0', '"errors": 0', '"skipped": 0')
        ),
        "the last step does not require 3 tests, 0 failures, 0 errors and 0 skipped",
    )

    # `on` is a boolean to YAML 1.1
    triggers = workflow.get("on", workflow.get(True)) or {}
    require("pull_request" in triggers, "the workflow does not run on pull requests")
    pull_request = triggers.get("pull_request") if isinstance(triggers, dict) else None
    require(
        not {"branches", "branches-ignore", "types"} & set(pull_request or {}),
        "pull requests are filtered by branch or type",
    )
    for options in triggers.values() if isinstance(triggers, dict) else ():
        require(
            not {"paths", "paths-ignore"} & set(options or {}), "a trigger has a path filter"
        )

    legs = [
        run for name, other in jobs.items() if name != _JOB
        for run in (step.get("run", "") for step in other.get("steps", []))
        if _WHOLE_SUITE.search(run)
    ]
    require(bool(legs), "no full-suite job")
    for run in legs:
        deselected = re.findall(r"--deselect[ =](\S+)", run)
        require(
            len(deselected) == 3 and set(deselected) == _IDS,
            "a full-suite leg does not deselect exactly the ids the job runs",
        )
    return found


def _load() -> dict[Any, Any]:
    return yaml.safe_load(_CI.read_text(encoding="utf-8"))


def test_the_mount_job_is_intact():
    assert problems(_load()) == []


def test_each_weakening_is_seen():
    def job(workflow: dict[Any, Any]) -> dict[str, Any]:
        return workflow["jobs"][_JOB]

    def step(workflow: dict[Any, Any], text: str) -> dict[str, Any]:
        return next(s for s in job(workflow)["steps"] if text in s.get("run", ""))

    def edit(text: str, old: str, new: str):
        def apply(workflow: dict[Any, Any]) -> None:
            target = step(workflow, text)
            assert old in target["run"], old
            target["run"] = target["run"].replace(old, new)

        return apply

    def full_suite(workflow: dict[Any, Any]) -> None:
        run = workflow["jobs"]["full-suite"]["steps"][-1]
        run["run"] = run["run"].replace(sorted(_IDS)[0], "tests/x.py::test_y")

    weakenings = [
        lambda w: w["jobs"].pop(_JOB),
        lambda w: job(w).update(name="other"),
        lambda w: job(w).update({"if": "false"}),
        lambda w: job(w).update({"continue-on-error": True}),
        lambda w: job(w).update(needs=["lint"]),
        lambda w: job(w).update({"runs-on": "ubuntu-latest"}),
        lambda w: step(w, "-m pytest").update({"continue-on-error": True}),
        lambda w: step(w, "-m pytest").update({"if": "always()"}),
        edit("-m pytest", sorted(_IDS)[0], ""),
        edit("-m pytest", "-rs", "-rs || true"),
        edit("mount --bind", "mkdir", "sudo mkdir"),
        edit('"tests": 3', '"tests": 3', '"tests": 2'),
        edit('"skipped": 0', '"skipped": 0', '"skipped": 1'),
        lambda w: job(w)["steps"].pop(),
        lambda w: w.setdefault("on", {}).update(pull_request={"paths": ["src/**"]}),
        full_suite,
        edit("apparmor_parser", "sudo apparmor_parser", "sudo sh -c 'true'; apparmor_parser"),
        edit("apparmor_parser", "userns,", "userns,\n  capability,"),
        edit("apparmor_parser", "/usr/bin/unshare flags", "/usr/bin/** flags"),
        lambda w: step(w, "-m pytest").update({"shell": "bash {0}"}),
        lambda w: w.update(defaults={"run": {"shell": "bash {0}"}}),
        lambda w: job(w).update(defaults={"run": {"shell": "bash {0}"}}),
        lambda w: job(w).update(container="ubuntu:26.04"),
        lambda w: job(w)["steps"].insert(0, {"uses": "someone/action@v1"}),
        lambda w: w["on"].update(pull_request={"branches": ["master"]}),
        lambda w: w["on"].update(pull_request={"branches-ignore": ["dev/**"]}),
        lambda w: w["on"].update(pull_request={"types": ["opened"]}),
    ]
    for index, weaken in enumerate(weakenings):
        workflow = _load()
        # normalise the trigger key, so a weakening can edit it
        workflow["on"] = workflow.pop(True, workflow.get("on"))
        assert problems(workflow) == [], "setup: intact before the weakening"
        weaken(workflow)
        assert problems(workflow), f"weakening {index} was not seen"
