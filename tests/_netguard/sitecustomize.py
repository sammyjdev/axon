"""Door 17: while AXON_TEST_NETGUARD=1, no connect reaches a guarded loopback port.

Python loads this module at the start of every process that has its folder on
PYTHONPATH; tests/conftest.py loads it by path into the pytest process. Start-up
imports only `sys`, `os` and importlib's machinery, so a child pays for nothing else.
"""

import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROBE = "axon.netguard.probe"
_DRIVERS = ("psycopg", "psycopg2")
_LOOPBACK_NAMES = ("", "localhost", "0.0.0.0", "::", "::1")  # noqa: S104 - compared, not bound


def _load_real_port():
    spec = importlib.util.spec_from_file_location(
        "_axon_netguard_ports", os.path.join(_HERE, "ports.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.REAL_DB_PORT


REAL_DB_PORT = _load_real_port()


class LiveDatabaseGuardError(BaseException):
    """A connect to a guarded port. Not an Exception, so a test's `except` cannot hide it."""


def active():
    return os.environ.get("AXON_TEST_NETGUARD") == "1"


def guarded_ports():
    extra = os.environ.get("AXON_NETGUARD_TEST_PORT", "") if active() else ""
    return {REAL_DB_PORT, int(extra)} if extra.isdigit() else {REAL_DB_PORT}


def _is_loopback_address(host):
    return host in _LOOPBACK_NAMES or host.startswith(("127.", "::ffff:127.", "::ffff:7f"))


def reaches_loopback(host):
    """True when the host is loopback, resolves to it, or cannot be resolved."""
    if isinstance(host, bytes):
        host = host.decode("ascii", "replace")
    host = str(host).strip("[]").split("%")[0].lower()
    if _is_loopback_address(host) or host.startswith(("/", "@")):
        return True
    import socket

    try:
        found = socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return True
    return any(_is_loopback_address(str(info[4][0]).split("%")[0]) for info in found)


def refuse(how, host, port):
    """Count the attempt in the current count file, then raise."""
    path = os.environ.get("AXON_NETGUARD_COUNT_FILE")
    if path:
        try:
            handle = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            try:
                os.write(handle, f"{how} {host}:{port}\n".encode("utf-8", "replace"))
            finally:
                os.close(handle)
        except OSError:
            pass
    raise LiveDatabaseGuardError(
        f"{how}: a test tried to connect to {host}:{port}, a guarded database port (door 17)"
    )


def _audit(event, args):
    if event == "socket.connect":
        address = args[1] if len(args) > 1 else None
        if not (isinstance(address, tuple) and len(address) >= 2 and active()):
            return
        if address[1] in guarded_ports() and reaches_loopback(address[0]):
            refuse("socket.connect", address[0], address[1])
    elif event == _PROBE:
        args[0].append(_PROBE)


_audit._axon_netguard_hook = True


def _unquote(text):
    """Percent-decode, without importing urllib into the process under test."""
    import re

    return re.sub("%([0-9A-Fa-f]{2})", lambda found: chr(int(found[1], 16)), text)


def _conninfo(text):
    """The host, hostaddr, port and service libpq would read from a connection string."""
    import re

    if not text.startswith(("postgresql://", "postgres://")):
        pairs = re.findall(r"(\w+)\s*=\s*('(?:[^'\\]|\\.)*'|[^\s']\S*|)", text)
        return {
            key: re.sub(r"\\(.)", r"\1", value[1:-1] if value[:1] == "'" else value)
            for key, value in pairs
        }
    rest, _, query = text.split("://", 1)[1].partition("?")
    hosts, ports = [], []
    for item in rest.partition("/")[0].rpartition("@")[2].split(","):
        found = re.fullmatch(r"(\[[^\]]*\]|[^:]*)(?::(\d*))?", item)
        hosts.append(_unquote(found[1]).strip("[]") if found else item)
        ports.append((found[2] if found else None) or "")
    params = {"host": ",".join(hosts), "port": ",".join(ports)}
    for part in query.split("&"):
        key, _, value = part.partition("=")
        if key in ("host", "hostaddr", "port", "service"):
            params[key] = _unquote(value)
    return {key: value for key, value in params.items() if value.strip(",")}


def guarded_libpq_target(args, kwargs):
    """The first (host, port) libpq would try on a guarded loopback port, or None."""
    text = args[0] if args else kwargs.get("conninfo", kwargs.get("dsn"))
    params = _conninfo(str(text)) if text else {}
    params.update({k: str(v) for k, v in kwargs.items() if v is not None})
    env = os.environ
    ports = (params.get("port") or env.get("PGPORT") or "").split(",")
    service = params.get("service") or env.get("PGSERVICE")
    if service and not any(ports):
        return f"service {service}", "?"  # its file names the port: nothing proves it safe
    named = (
        params.get("host") or env.get("PGHOST"),
        params.get("hostaddr") or env.get("PGHOSTADDR"),
    )
    guarded = guarded_ports()
    for hosts in [value.split(",") for value in named if value] or [[""]]:
        for index, host in enumerate(hosts):
            text = ports[index] if index < len(ports) else ports[0] if len(ports) == 1 else ""
            port = int(text) if text.strip().isdigit() else 5432
            if port in guarded and reaches_loopback(host):
                return host or "localhost", port
    return None


def _check(how, args, kwargs):
    target = guarded_libpq_target(args, kwargs) if active() else None
    if target is not None:
        refuse(how, *target)


def _wrap_driver(module):
    entry = getattr(module, "connect", None)
    if entry is not None and not getattr(entry, "_axon_netguard_wrapper", False):
        module.connect = _guarded_function(entry, f"{module.__name__}.connect")
    for owner in ("Connection", "AsyncConnection"):
        cls = getattr(module, owner, None)
        bound = getattr(cls, "connect", None)
        if bound is None or getattr(bound, "_axon_netguard_wrapper", False):
            continue
        how = f"{module.__name__}.{owner}.connect"
        if hasattr(bound, "__func__"):
            cls.connect = classmethod(_guarded_method(bound.__func__, how))
        else:
            cls.connect = staticmethod(_guarded_function(bound, how))


def _guarded_function(original, how):
    def connect(*args, **kwargs):
        _check(how, args, kwargs)
        return original(*args, **kwargs)

    connect._axon_netguard_wrapper = True
    return connect


def _guarded_method(original, how):
    def connect(cls, *args, **kwargs):
        _check(how, args, kwargs)
        return original(cls, *args, **kwargs)

    connect._axon_netguard_wrapper = True
    return connect


class _Finder:
    _axon_netguard_finder = True

    def __init__(self):
        self._busy = set()

    def find_spec(self, name, path=None, target=None):
        if not active():
            return None
        if name == "uvloop":
            raise ImportError("uvloop is blocked in tests: its connects raise no audit event")
        if name not in _DRIVERS or name in self._busy:
            return None
        self._busy.add(name)
        try:
            spec = importlib.util.find_spec(name)
        finally:
            self._busy.discard(name)
        if spec is None or not hasattr(spec.loader, "exec_module"):
            return spec
        original = spec.loader.exec_module

        def exec_module(module):
            original(module)
            _wrap_driver(module)

        spec.loader.exec_module = exec_module
        return spec


def missing():
    """What of the guard is not installed in this process."""
    absent = []
    if not any(getattr(f, "_axon_netguard_finder", False) for f in sys.meta_path):
        absent.append("uvloop finder")
    state = getattr(sys, "_axon_netguard", None)
    heard = []
    sys.audit(_PROBE, heard)
    if state is None or not getattr(state.audit, "_axon_netguard_hook", False) or not heard:
        absent.append("audit hook")
    return absent


def install():
    """Install once per process; a driver that is already loaded is wrapped at once."""
    state = getattr(sys, "_axon_netguard", None)
    if state is not None:
        return state
    for name in _DRIVERS:
        if sys.modules.get(name) is not None and name != "psycopg2":
            _wrap_driver(sys.modules[name])
    if "uvloop" in sys.modules:
        sys.modules["uvloop"] = None
    sys.addaudithook(_audit)
    sys.meta_path.insert(0, _Finder())
    sys._axon_netguard = type(sys.implementation)(
        audit=_audit,
        guarded_libpq_target=guarded_libpq_target,
        guarded_ports=guarded_ports,
        missing=missing,
        reaches_loopback=reaches_loopback,
        refuse=refuse,
    )
    return sys._axon_netguard


if active():
    install()
