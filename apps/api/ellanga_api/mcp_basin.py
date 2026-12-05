"""Ellanga MCP server: the basin tools over the Model Context Protocol (streamable HTTP at /mcp).

Any MCP client (an IDE agent, another assistant) can list and call the same tools the Ellanga copilot uses.
"""

from __future__ import annotations

from typing import Any

from ellanga_api.ai import tools

try:  # mcp >= 2.0 renamed FastMCP to MCPServer
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # pragma: no cover - older mcp releases
    from mcp.server.fastmcp import FastMCP as _Server  # type: ignore[no-redef]


def build_server() -> Any:
    """A fresh MCP server with every basin tool (one per app, so each app owns its session manager)."""
    server = _Server(
        name="ellanga-basin",
        instructions=(
            "Tools over real village tanks around Anuradhapura, Sri Lanka: "
            "lookup, status, risk, plans, forecast."
        ),
    )
    for fn in tools.TOOLS:
        server.tool()(fn)
    return server


def asgi_app() -> Any:
    """Stateless JSON streamable-HTTP app (mount at /mcp); DNS-rebinding checks are left to the platform."""
    from mcp.server.transport_security import TransportSecuritySettings

    return build_server().streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
