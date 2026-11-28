"""Minimal harmless MCP server exposing ``get_demo_status`` for Phase 2 validation.

This server contains zero RefundGuard business logic and zero secrets. It is
intended to sit behind the real AgntID runtime enforcement layer during Phase 2
connectivity testing.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone

try:
    from mcp.server.mcpserver import MCPServer as _MCPServerClass
    _USING_MCP_V2 = True
except ImportError:  # mcp < 2.0 (required by agntid-sdk)
    from mcp.server.fastmcp import FastMCP as _MCPServerClass  # type: ignore[no-redef]
    _USING_MCP_V2 = False

from mcp.server.transport_security import TransportSecuritySettings


def create_demo_server(*, host: str = "127.0.0.1", port: int = 8010) -> _MCPServerClass:
    """Create the harmless MCP server exposing only ``get_demo_status``."""
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:*", "localhost:*", "host.docker.internal:*"],
    )
    if _USING_MCP_V2:
        server = _MCPServerClass("refundguard-phase2-demo")
    else:
        server = _MCPServerClass(
            "refundguard-phase2-demo",
            host=host,
            port=port,
            transport_security=transport_security,
        )

    @server.tool()
    def get_demo_status(component: str = "phase2-connectivity") -> str:
        """Return a harmless read-only status payload for Phase 2 connectivity tests."""
        payload = {
            "status": "ok",
            "tool": "get_demo_status",
            "component": component,
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "note": "Harmless Phase 2 test tool; no RefundGuard logic executed.",
        }
        return json.dumps(payload)

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Harmless Phase 2 MCP server (get_demo_status).")
    parser.add_argument(
        "--transport",
        choices=("stdio", "sse", "streamable-http"),
        default="stdio",
        help="MCP server transport (default: stdio)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for HTTP/SSE transports")
    parser.add_argument("--port", type=int, default=8010, help="Bind port for HTTP/SSE transports")
    args = parser.parse_args()

    server = create_demo_server(host=args.host, port=args.port)
    if args.transport == "stdio" or not _USING_MCP_V2:
        server.run(transport=args.transport)
    else:
        server.run(transport=args.transport, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
