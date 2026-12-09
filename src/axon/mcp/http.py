"""`axon serve --transport http` (Fase 4, S4, crit 12-13, door 4).

MCP streamable HTTP in stateless mode on a loopback host, path `/mcp`:

- the host must be loopback, or the command exits 1 before binding;
- every request needs `Authorization: Bearer <token>`, the token being the content of
  `AXON_MCP_TOKEN_FILE` with surrounding whitespace removed (32 characters at least);
  any other request gets `401 {"error": "unauthorized"}` and runs no tool;
- a `Host` other than `127.0.0.1:<port>` or `localhost:<port>` gets 421, an `Origin` from
  elsewhere 403 (the SDK's DNS-rebinding protection);
- no session is kept between requests, so a restart of the server costs no client a
  `404 Session not found`.

The token is compared in constant time and never printed or logged.
"""

from __future__ import annotations

import hmac
import ipaddress
import os
from typing import Any

TOKEN_FILE_ENV = "AXON_MCP_TOKEN_FILE"  # noqa: S105 - a variable name, no secret
TOKEN_MIN_LEN = 32


class ServeRefused(Exception):
    """The server refuses to start; the message is a closed code and a hint."""


def is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def load_token() -> str:
    """The token, or ServeRefused(`mcp_token_missing`). Its value never leaves here."""
    path = os.environ.get(TOKEN_FILE_ENV, "").strip()
    if not path:
        raise ServeRefused(f"mcp_token_missing: {TOKEN_FILE_ENV} is not set")
    try:
        with open(path, encoding="utf-8") as handle:
            token = handle.read().strip()
    except (OSError, UnicodeDecodeError):
        raise ServeRefused("mcp_token_missing: the token file cannot be read") from None
    if len(token) < TOKEN_MIN_LEN:
        raise ServeRefused(f"mcp_token_missing: the token is shorter than {TOKEN_MIN_LEN}")
    return token


class BearerGate:
    """ASGI middleware: a request to the app without the token is answered 401."""

    def __init__(self, app: Any, token: str) -> None:
        self._app = app
        self._token = token.encode("utf-8")

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self._app(scope, receive, send)
            return
        given = b""
        for name, value in scope.get("headers") or ():
            if name.lower() == b"authorization":
                given = value
                break
        scheme, _, credential = given.partition(b" ")
        if scheme.lower() != b"bearer" or not hmac.compare_digest(
            credential.strip(), self._token
        ):
            body = b'{"error": "unauthorized"}'
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [(b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode())],
            })
            await send({"type": "http.response.body", "body": body})
            return
        await self._app(scope, receive, send)


def build_app(server: Any, token: str, port: int) -> Any:
    """The ASGI app of `server`: stateless streamable HTTP behind the bearer gate."""
    from mcp.server.transport_security import TransportSecuritySettings

    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[f"127.0.0.1:{port}", f"localhost:{port}"],
        allowed_origins=[f"http://127.0.0.1:{port}", f"http://localhost:{port}"],
    )
    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        transport_security=security,
    )
    return BearerGate(app, token)


def serve(host: str, port: int, tools: str | None) -> None:
    """Check the host and the token, then serve until stopped. ServeRefused before binding."""
    if not is_loopback(host):
        raise ServeRefused(f"refusing non-loopback host {host}")
    token = load_token()
    if tools == "memory":
        from axon.mcp.memory_tools import mcp as server
    elif tools is None:
        from axon.mcp.server import mcp as server
    else:
        raise ServeRefused(f"unknown tool profile {tools}")
    import uvicorn

    app = build_app(server, token, port)
    uvicorn.run(app, host=host, port=port, log_level="warning", access_log=False,
                server_header=False)
