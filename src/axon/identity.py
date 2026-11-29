"""The identity declaration, the privacy gates it fixes and who may capture (F0.4, D1).

Capture is closed until `axon bootstrap --identity` has written the identity
file. Every capture entry point calls `require_identity`; reads never do.

Work under the restricted root is never captured: `workspace_verdict` is the one
rule for where that is (F0.4b).
"""

from __future__ import annotations

import os
import posixpath
import subprocess
import sys
import tomllib
import unicodedata
import uuid
from collections.abc import Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from axon import mount_evidence
from axon.mount_evidence import Unproven

IDENTITY_FILE = "identity.toml"
STORE = "default"
_GATE_NONE = "none"


class IdentityMissingError(RuntimeError):
    """Capture refused. `code` is `identity_missing`, `identity_invalid` or
    `restricted_root_unconfigured`; the first that applies is reported."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"capture refused: {detail} ({code}). Run: axon bootstrap --identity")
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Identity:
    restricted_root: str
    work_projects: tuple[str, ...]


@dataclass(frozen=True)
class Gates:
    #: The value that decides, as given: a path, "none", or None when none is named.
    restricted_root: str | None
    restricted_configured: bool
    #: None when unconfigured.
    work_projects: frozenset[str] | None


def _configured_path() -> Path | None:
    """The identity path `AXON_CONFIG` asks for, or None when it asks for none."""
    config = os.environ.get("AXON_CONFIG", "")
    if not config.strip():
        return None
    return Path(config).expanduser().parent / IDENTITY_FILE


def _global_config_dir() -> Path:
    if sys.platform == "win32":
        appdata = os.environ.get("APPDATA", "").strip()
        return (Path(appdata) if appdata else Path.home() / "AppData" / "Roaming") / "axon"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "axon"
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    # a blank or relative value is ignored, as the XDG spec says
    base = Path(xdg) if xdg and Path(xdg).is_absolute() else Path.home() / ".config"
    return base / "axon"


def displayed_identity_path() -> Path:
    """The identity path for messages; never raises on a bad `AXON_CONFIG`."""
    return _configured_path() or _global_config_dir() / IDENTITY_FILE


def identity_path() -> Path:
    path = displayed_identity_path()
    if _configured_path() is not None and not path.is_absolute():
        raise IdentityMissingError("identity_invalid", "AXON_CONFIG must be an absolute path")
    return path


def _is_directory(value: str) -> bool:
    try:
        path = Path(value).expanduser()
        return path.is_absolute() and path.is_dir()
    except (OSError, ValueError, RuntimeError):
        return False


def restricted_root_is_configured(value: str | None) -> bool:
    return value is not None and (value == _GATE_NONE or _is_directory(value))


def normalize_names(names: Sequence[str]) -> list[str]:
    return sorted({name.strip().lower() for name in names if name.strip()})


def parse_names(raw: str) -> list[str] | None:
    """A comma-separated project list; the single token `none` is the empty list.
    None when it holds no name at all."""
    names = normalize_names(raw.split(","))
    if not names:
        return None
    return [] if names == [_GATE_NONE] else names


def _parse(text: str) -> Identity:
    """The identity in `text`; ValueError naming the problem when it is invalid."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"unparseable TOML: {exc}") from None
    version = data.get("version")
    if type(version) is not int or version != 1:
        raise ValueError("version must be 1")
    if data.get("store") != STORE:
        raise ValueError(f'store must be "{STORE}" until F2.1')
    gates = data.get("gates")
    if not isinstance(gates, dict):
        raise ValueError("the [gates] table is missing")
    root = gates.get("restricted_root")
    try:
        root_ok = isinstance(root, str) and (
            root == _GATE_NONE or Path(root).expanduser().is_absolute()
        )
    except RuntimeError:  # `~someone` with no such user
        root_ok = False
    if not root_ok:
        raise ValueError('restricted_root must be "none" or an absolute path')
    names = gates.get("work_projects")
    if not isinstance(names, list) or not all(isinstance(n, str) and n.strip() for n in names):
        raise ValueError("work_projects must be a list of non-empty names")
    return Identity(restricted_root=root, work_projects=tuple(normalize_names(names)))


def read_identity(path: Path) -> Identity:
    """The identity at `path`; IdentityMissingError when absent or invalid."""
    try:
        return _parse(path.read_bytes().decode("utf-8"))
    except (FileNotFoundError, NotADirectoryError):
        raise IdentityMissingError(
            "identity_missing", f"no identity declaration at {path}"
        ) from None
    except UnicodeDecodeError:
        raise IdentityMissingError("identity_invalid", "not UTF-8 text") from None
    except OSError as exc:
        raise IdentityMissingError(
            "identity_invalid", f"unreadable: {type(exc).__name__}"
        ) from None
    except ValueError as exc:
        raise IdentityMissingError("identity_invalid", " ".join(str(exc).split())) from None


def load_identity() -> Identity:
    return read_identity(identity_path())


def resolve_gates() -> Gates:
    """Each gate from its variable when set and non-empty, else from the identity
    file. A set variable decides even when its value is invalid. Never raises."""
    try:
        declared: Identity | None = load_identity()
    except (IdentityMissingError, RuntimeError):  # RuntimeError: no home directory
        declared = None

    root = os.environ.get("AXON_RESTRICTED_ROOT", "").strip()
    restricted = root or (declared.restricted_root if declared else None)

    names = parse_names(os.environ.get("AXON_WORK_PROJECTS", ""))
    if names is None and declared:
        names = list(declared.work_projects)

    return Gates(
        restricted_root=restricted,
        restricted_configured=restricted_root_is_configured(restricted),
        work_projects=None if names is None else frozenset(names),
    )


class Containment(Enum):
    """Where a location is. `UNCLEAR` counts as restricted on every write surface."""

    IN = "in"
    OUT = "out"
    UNCLEAR = "unclear"


_unclear_reason: ContextVar[str] = ContextVar("axon_unclear_reason", default="unresolved")


def unclear_reason() -> str:
    """Why the last verdict of this context was `UNCLEAR`: a path-free token."""
    return _unclear_reason.get()


def _unclear(exc: Exception) -> Containment:
    _unclear_reason.set(exc.reason if isinstance(exc, Unproven) else "unresolved")
    return Containment.UNCLEAR


def named_restricted_root() -> str | None:
    """The restricted root that decides, or None for no tree at all."""
    # only tests set the override, and only on a module they imported
    importer = sys.modules.get("axon.activity.importer")
    override = getattr(importer, "RESTRICTED_ROOT", None)
    if override is not None:
        return os.fspath(override)
    root = resolve_gates().restricted_root
    return None if root == _GATE_NONE else root


def _lexical_key(text: str, base: str) -> str:
    key = posixpath.normpath(text if posixpath.isabs(text) else posixpath.join(base, text))
    if not posixpath.isabs(key):
        raise ValueError("no absolute base")
    # POSIX keeps exactly two leading slashes; Linux gives them no meaning
    return "/" + key.lstrip("/")


def _expand(value: str | Path, base: str | Path | None) -> tuple[str, str]:
    """(text, base): `value` with its `~` expanded, and the directory it is relative to."""
    text = os.fspath(value)
    if "\0" in text:
        raise ValueError("embedded NUL")
    expanded = os.path.expanduser(text)
    if text.startswith("~") and expanded == text:
        raise ValueError("unknown user or no home directory")
    if posixpath.isabs(expanded):
        return expanded, "/"
    return expanded, os.getcwd() if base is None else os.fspath(base)


def _resolve(path: str) -> tuple[str, str]:
    """(physical key, deepest existing ancestor of `path`, resolved).

    Only a missing tail is set aside: it cannot be a link. A loop, a denied
    directory and a dangling link all raise.
    """
    tail: list[str] = []
    while True:
        try:
            anchor = os.path.realpath(path, strict=True)
            return posixpath.join(anchor, *reversed(tail)), anchor
        except (FileNotFoundError, NotADirectoryError):
            if os.path.lexists(path) or path == posixpath.dirname(path):
                raise
            tail.append(posixpath.basename(path))
            path = posixpath.dirname(path)


def _physical_key(lexical: str) -> str:
    return _resolve(lexical)[0]


def _spellings(value: str | Path, base: str | Path | None) -> list[str]:
    """The lexical key and, where `..` follows a link, the path the kernel reads."""
    text, base_text = _expand(value, base)
    found = [_lexical_key(text, base_text)]
    if ".." in text.split("/"):
        found.append(_lexical_key(_physical_key(posixpath.join(base_text, text)), "/"))
    return found


def _within(key: str, root_key: str) -> bool:
    return posixpath.commonpath([key, root_key]) == root_key


def _folded(key: str) -> str:
    """Case and Unicode form removed. It only ever withholds `OUT`."""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", key).casefold())


@dataclass(frozen=True)
class _Keys:
    all: tuple[str, ...]
    #: The resolved existing directory each key hangs from.
    anchors: tuple[str, ...]
    physical: str


def _keys(value: str | Path, base: str | Path | None) -> _Keys:
    keys: list[str] = []
    anchors: list[str] = []
    for lexical in _spellings(value, base):
        physical, anchor = _resolve(lexical)
        keys += [lexical, physical]
        anchors.append(anchor if os.path.isdir(anchor) else posixpath.dirname(anchor))
    return _Keys(tuple(dict.fromkeys(keys)), tuple(dict.fromkeys(anchors)), keys[-1])


def _compare(path: _Keys, root: _Keys, *, inside: bool = True) -> bool:
    """True when a key of `path` is within a key of `root` (or the other way round).

    Raises Unproven when no exact pair is but a pair of folded names is.
    """
    pairs = [(p, r) if inside else (r, p) for p in path.all for r in root.all]
    failed = False
    for key, root_key in pairs:
        try:
            if _within(key, root_key):
                return True
        except ValueError:
            failed = True
    if failed:
        raise Unproven("unresolved")
    if any(_within(_folded(key), _folded(root_key)) for key, root_key in pairs):
        raise Unproven("name_alias")
    return False


def _mount_out_proven(path: _Keys, root: _Keys, base: str | Path | None) -> None:
    """Raise Unproven unless the kernel's evidence separates `path` from `root`."""
    anchors = [*path.anchors, *root.anchors]
    if base is not None:
        anchors.append(_keys(base, None).anchors[0])
    for anchor in path.anchors:
        mount_evidence.prove_separate(
            anchors=anchors,
            checked=[*path.all, *path.anchors, *root.all, *root.anchors],
            candidate=anchor,
            root=root.physical,
        )


def _contained(path: str | Path, base: str | Path | None) -> Containment:
    if path == "":
        return Containment.OUT
    root = named_restricted_root()
    if root is None:
        return Containment.OUT
    path_keys, root_keys = _keys(path, base), _keys(root, base)
    if _compare(path_keys, root_keys):
        return Containment.IN
    relative = not posixpath.isabs(_expand(path, base)[0])
    _mount_out_proven(path_keys, root_keys, base if relative else None)
    return Containment.OUT


def containment(path: str | Path, *, base: str | Path | None = None) -> Containment:
    """Whether `path` is the restricted root or below it. Never raises.

    `OUT` needs every key of both to be resolved and apart, and the kernel's own
    evidence that they are not one place under two names.
    """
    try:
        return _contained(path, base)
    except Exception as exc:  # unproven is not outside
        return _unclear(exc)


def contains_restricted_root(location: str | Path) -> Containment:
    """`IN` when the restricted root lies inside `location`. Never raises."""
    try:
        root = named_restricted_root()
        if root is None:
            return Containment.OUT
        path_keys, root_keys = _keys(location, None), _keys(root, None)
        if _compare(path_keys, root_keys, inside=False):
            return Containment.IN
        for anchor in root_keys.anchors:
            if mount_evidence.shares_identity(anchor, path_keys.physical):
                raise Unproven("name_alias")
        return Containment.OUT
    except Exception as exc:
        return _unclear(exc)


_GIT_TIMEOUT_S = 5


def _git_location(target: str, question: str) -> str | None:
    """git's answer about `target`, None when it is in no repository, else Unproven."""
    from axon.store.pending import clean_git_env

    env = clean_git_env()
    try:
        # S603: argv list, no shell; `question` is one of two fixed rev-parse options
        # S607: git is looked up on PATH because its location differs per machine
        done = subprocess.run(  # noqa: S603
            ["git", "-C", target, "rev-parse", question],  # noqa: S607
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=_GIT_TIMEOUT_S,
            env=env,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Unproven("git_failed") from None
    answer = done.stdout.removesuffix("\n")
    if done.returncode == 0 and answer:
        return posixpath.join(target, answer)
    if "not a git repository" not in done.stderr or _has_git_entry(target):
        raise Unproven("git_failed")
    return None


def _has_git_entry(target: str) -> bool:
    """True when `.git` exists in `target` or above: git rejected a repository's link."""
    for directory in {
        *mount_evidence.ancestors(target),
        *mount_evidence.ancestors(os.path.realpath(target, strict=True)),
    }:
        try:
            os.lstat(posixpath.join(directory, ".git"))
        except (FileNotFoundError, NotADirectoryError):
            continue
        return True
    return False


def _deepest_directory(path: str) -> str:
    while not os.path.isdir(path):
        path = posixpath.dirname(path)
    return path


def _workspace(location: str | Path, base: str | Path | None) -> Containment:
    if location == "" or named_restricted_root() is None:
        return Containment.OUT
    unclear: str | None = None

    def judge(verdict: Containment) -> bool:
        nonlocal unclear
        if verdict is Containment.UNCLEAR:
            unclear = unclear or unclear_reason()
        return verdict is Containment.IN

    if judge(containment(location, base=base)):
        return Containment.IN
    for spelling in _spellings(location, base):
        target = _deepest_directory(spelling)
        if judge(containment(target)):
            return Containment.IN
        for question in ("--show-toplevel", "--git-common-dir"):
            try:
                answer = _git_location(target, question)
            except Exception as exc:
                judge(_unclear(exc))
                continue
            if answer is not None and judge(containment(answer)):
                return Containment.IN
    if unclear is not None:
        raise Unproven(unclear)
    return Containment.OUT


def workspace_verdict(location: str | Path, *, base: str | Path | None = None) -> Containment:
    """Whether work at `location` is in the restricted tree. Never raises.

    Judges the location, its deepest existing directory and that directory's git
    top level and common dir, so a worktree of a repository in the tree is in it.
    """
    try:
        return _workspace(location, base)
    except Exception as exc:
        return _unclear(exc)


def _repository_git(where: str, args: Sequence[str], *, unset: bool = False) -> str:
    """git's output for a question that must be answered, else Unproven. With
    `unset`, exit 1 answers "" (`config --get` of a key that is not set)."""
    from axon.store.pending import clean_git_env

    env = clean_git_env()
    try:
        # S603: argv list, no shell; fixed questions about a repository git named
        # S607: git is looked up on PATH because its location differs per machine
        done = subprocess.run(  # noqa: S603
            ["git", "-C", where, *args],  # noqa: S607
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="surrogateescape",  # these are paths
            timeout=_GIT_TIMEOUT_S,
            env=env,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        raise Unproven("git_failed") from None
    if unset and done.returncode == 1:
        return ""
    if done.returncode != 0:
        raise Unproven("git_failed")
    return done.stdout


def _working_trees(where: str, selector: Sequence[str]) -> list[str]:
    """Every working tree git knows for the repository `selector` names."""

    def ask(*args: str) -> str:
        return _repository_git(where, [*selector, *args]).removesuffix("\n")

    git_dir = posixpath.join(where, ask("rev-parse", "--git-dir"))
    common = posixpath.join(where, ask("rev-parse", "--git-common-dir"))
    configured = _repository_git(
        where, [f"--git-dir={common}", "config", "--get", "core.worktree"], unset=True
    ).removesuffix("\n")
    listed: list[str] = []
    records = ask("worktree", "list", "--porcelain", "-z").split("\0\0")
    for number, record in enumerate(records):
        fields = record.split("\0")
        if not fields[0].startswith("worktree "):
            continue
        path = fields[0].removeprefix("worktree ")
        if number == 0:
            if "bare" in fields:
                continue
            # git lists the git directory for `--separate-git-dir`: the main
            # working tree is then unknown from a linked worktree
            if (
                not configured
                and not os.path.lexists(posixpath.join(path, ".git"))
                and os.path.realpath(git_dir) != os.path.realpath(common)
            ):
                raise Unproven("git_failed")
        listed.append(path)
    if not listed and not records[0]:
        raise Unproven("git_failed")
    if configured:
        listed.append(posixpath.join(common, configured))
    return listed


def hosting_repository_verdict(
    where: str | Path, *, git_dirs: Sequence[str] = (), work_tree: str | None = None
) -> Containment:
    """Whether the restricted root is, or is inside, a working tree of the
    repository git finds from `where` or of one that `git_dirs` name. Never raises."""
    unclear: str | None = None
    try:
        if named_restricted_root() is None:
            return Containment.OUT
        base = os.fspath(where)
        selectors = [[f"--git-dir={posixpath.join(base, value)}"] for value in git_dirs]
        trees = [posixpath.join(base, work_tree)] if work_tree else []
    except Exception as exc:
        return _unclear(exc)
    try:
        if _git_location(base, "--git-common-dir") is not None:
            selectors.insert(0, [])
            top = _repository_git(base, ["rev-parse", "--show-toplevel"])
            trees.append(top.removesuffix("\n"))
    except Exception as exc:
        _unclear(exc)
        unclear = unclear_reason()
    for selector in selectors:
        try:
            trees += _working_trees(base, selector)
        except Exception as exc:
            _unclear(exc)
            unclear = unclear or unclear_reason()
    for tree in dict.fromkeys(trees):
        verdict = contains_restricted_root(tree)
        if verdict is Containment.IN:
            return verdict
        if verdict is Containment.UNCLEAR:
            unclear = unclear or unclear_reason()
    if unclear is None:
        return Containment.OUT
    _unclear_reason.set(unclear)
    return Containment.UNCLEAR


def workspace_is_restricted(location: str | Path, *, base: str | Path | None = None) -> bool:
    return workspace_verdict(location, base=base) is not Containment.OUT


def _check() -> None:
    load_identity()
    if not resolve_gates().restricted_configured:
        source = (
            "AXON_RESTRICTED_ROOT"
            if os.environ.get("AXON_RESTRICTED_ROOT", "").strip()
            else "the identity file"
        )
        # no path here: this text also reaches the MCP client
        raise IdentityMissingError(
            "restricted_root_unconfigured",
            f"restricted_root from {source} is not an existing absolute directory",
        )


def require_identity(*, record: bool = True, where: str | os.PathLike[str] | None = None) -> None:
    """Raise IdentityMissingError unless this machine may capture.

    Entry points pass ``record=True``, once per refusal, with the directory the
    capture came from (default: cwd). The store backstop only raises.
    """
    try:
        _check()
    except IdentityMissingError as exc:
        if record:
            _record(exc, where)
        raise


def _record(refusal: IdentityMissingError, where: str | os.PathLike[str] | None) -> None:
    from axon.store.pending import record_spool_refusal

    if where is None:
        try:
            where = os.getcwd()
        except OSError:
            where = "."
    record_spool_refusal(os.fspath(where), refusal.detail, code=refusal.code)


def _toml_string(value: str) -> str:
    from axon.config.runtime import _format_toml_string

    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise ValueError("a value contains a control character")
    return _format_toml_string(value)


def format_identity(restricted_root: str, work_projects: Sequence[str], declared_at: str) -> str:
    names = ", ".join(_toml_string(name) for name in work_projects)
    return (
        "version = 1\n"
        f"store = {_toml_string(STORE)}\n"
        f"declared_at = {_toml_string(declared_at)}\n"
        "\n"
        "[gates]\n"
        f"restricted_root = {_toml_string(restricted_root)}\n"
        f"work_projects = [{names}]\n"
    )


def write_identity(path: Path, text: str) -> None:
    """Replace `path` atomically; it is mode 0600 before it appears (POSIX)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    handle = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(text.encode("utf-8"))
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
