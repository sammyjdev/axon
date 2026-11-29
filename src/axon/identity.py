"""Red-run stub: the names the new tests import, with no behaviour."""

import os
import sys  # noqa: F401
from pathlib import Path


class IdentityMissingError(RuntimeError):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code
        self.detail = detail


def identity_path():
    return Path(os.devnull)


def require_identity(**_kw):
    return None


def resolve_gates():
    raise NotImplementedError("no gates at base")


def format_identity(*_a):
    raise NotImplementedError("no writer at base")
