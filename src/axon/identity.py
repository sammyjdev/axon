"""The identity declaration, the privacy gates it fixes and who may capture (F0.4, D1).

Capture is closed until `axon bootstrap --identity` has written the identity
file. Every capture entry point calls `require_identity`; reads never do.
"""

from __future__ import annotations

import os
import sys
import tomllib
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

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
