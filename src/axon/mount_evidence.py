"""Kernel evidence that two directories are really separate (F0.4b, Linux only).

Paths that look disjoint can be one directory: a bind mount, a case-insensitive
name. `prove_separate` is what stands between such a pair and "outside": it
returns only when this process's own mount evidence is complete, unchanged and
shows one mount with nothing mounted below either side. Everything else raises
`Unproven` with a path-free token. Nothing is cached between calls, and no
setting or caller argument supplies the evidence.
"""

from __future__ import annotations

import os
import posixpath
import re
from collections.abc import Iterable
from dataclasses import dataclass

#: Local filesystems whose names are exact. Any other type is refused.
TRUSTED_FILESYSTEMS = frozenset({"ext2", "ext3", "ext4", "xfs", "btrfs", "tmpfs", "overlay"})

_OCTAL = re.compile(rb"\\([0-7]{3})")


class Unproven(Exception):
    """Separation could not be shown; `reason` never carries a path."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class _Mount:
    id: int
    point: str
    fstype: str


# The readers below are this module's only contact with the kernel.


def read_namespace() -> str:
    return os.readlink("/proc/self/ns/mnt")


def read_mountinfo() -> bytes:
    with open("/proc/self/mountinfo", "rb") as handle:
        return handle.read()


def open_anchor(path: str) -> int:
    return os.open(path, os.O_PATH | os.O_DIRECTORY | os.O_CLOEXEC | os.O_NOFOLLOW)


def read_fdinfo(fd: int, path: str) -> str:
    """The kernel's record of the opened directory; `path` only names it to tests."""
    with open(f"/proc/self/fdinfo/{fd}", encoding="ascii") as handle:
        return handle.read()


def fd_identity(fd: int) -> tuple[int, int]:
    stat = os.fstat(fd)
    return stat.st_dev, stat.st_ino


def path_identity(path: str) -> tuple[int, int]:
    stat = os.stat(path)
    return stat.st_dev, stat.st_ino


def _unescape(field: bytes) -> str:
    return os.fsdecode(_OCTAL.sub(lambda match: bytes([int(match[1], 8)]), field))


def _parse(text: bytes) -> dict[int, _Mount]:
    """Every mount by id. ValueError unless each record is whole and unambiguous."""
    mounts: dict[int, _Mount] = {}
    for line in text.splitlines():
        # id parent major:minor root point options [optional...] - type source options
        fields = line.split(b" ")
        end = fields.index(b"-", 6)
        if len(fields) < end + 4:
            raise ValueError("short mountinfo record")
        mount = _Mount(int(fields[0]), _unescape(fields[4]), os.fsdecode(fields[end + 1]))
        int(fields[1])
        if not mount.point.startswith("/") or mount.id in mounts:
            raise ValueError("ambiguous mountinfo record")
        mounts[mount.id] = mount
    return mounts


def _mount_id(fdinfo: str) -> int:
    (value,) = (line[7:] for line in fdinfo.splitlines() if line.startswith("mnt_id:"))
    return int(value)


def within(key: str, root: str) -> bool:
    return posixpath.commonpath([key, root]) == root


def ancestors(path: str) -> list[str]:
    """`path` and every directory above it."""
    found = [path]
    while path != posixpath.dirname(path):
        path = posixpath.dirname(path)
        found.append(path)
    return found


def root_identity(root: str) -> tuple[int, int] | None:
    """None when the root does not exist yet."""
    try:
        return path_identity(root)
    except (FileNotFoundError, NotADirectoryError):
        return None


def shares_identity(anchor: str, root: str) -> bool:
    """True when `anchor` or a directory above it is the same directory as `root`."""
    identity = root_identity(root)
    return identity is not None and any(
        path_identity(directory) == identity for directory in ancestors(anchor)
    )


def prove_separate(
    *, anchors: Iterable[str], checked: Iterable[str], candidate: str, root: str
) -> None:
    """Return when the evidence shows `candidate` outside `root`, else raise `Unproven`.

    `anchors` are the resolved existing directories involved; `checked` every key
    that must have nothing mounted at or below it.
    """
    opened: dict[str, int] = {}
    try:
        _prove(opened, sorted(set(anchors)), sorted(set(checked)), candidate, root)
    except Unproven:
        raise
    except Exception:  # an unreadable, malformed or unsupported primitive proves nothing
        raise Unproven("mount_evidence") from None
    finally:
        for fd in opened.values():
            os.close(fd)


def _prove(
    opened: dict[str, int], anchors: list[str], checked: list[str], candidate: str, root: str
) -> None:
    namespace = read_namespace()
    table = read_mountinfo()
    mounts = _parse(table)
    identities: dict[str, tuple[int, int]] = {}
    ids: set[int] = set()
    for anchor in anchors:
        opened[anchor] = open_anchor(anchor)
        identities[anchor] = fd_identity(opened[anchor])
        ids.add(_mount_id(read_fdinfo(opened[anchor], anchor)))
    if not ids <= mounts.keys():
        raise Unproven("mount_evidence")
    if len(ids) != 1:
        raise Unproven("mount_separate")
    proven = mounts[ids.pop()]

    for anchor in anchors:
        covering = [mount for mount in mounts.values() if within(anchor, mount.point)]
        depth = max(len(mount.point) for mount in covering)
        if [m for m in covering if len(m.point) == depth] != [proven]:
            raise Unproven("mount_evidence")
    for mount in mounts.values():
        if mount != proven and any(within(mount.point, key) for key in checked):
            raise Unproven("mount_below")
    if shares_identity(candidate, root):
        raise Unproven("name_alias")
    if proven.fstype not in TRUSTED_FILESYSTEMS:
        raise Unproven("filesystem_type")

    unchanged = (
        read_namespace() == namespace
        and read_mountinfo() == table
        and all(
            fd_identity(opened[anchor]) == identity and path_identity(anchor) == identity
            for anchor, identity in identities.items()
        )
    )
    if not unchanged:
        raise Unproven("mount_changed")
