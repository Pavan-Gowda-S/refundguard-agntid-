"""RefundGuard simulated MCP tool server (must sit strictly behind AgntID Runtime)."""

from __future__ import annotations

import argparse
import json

try:
    from mcp.server.mcpserver import MCPServer as _MCPServerClass
    _USING_MCP_V2 = True
except ImportError:  # mcp < 2.0 (required by agntid-sdk)
    from mcp.server.fastmcp import FastMCP as _MCPServerClass  # type: ignore[no-redef]
    _USING_MCP_V2 = False

from mcp.server.transport_security import TransportSecuritySettings

from refund_guard.store import MockRefundStore


def create_refund_server(
    store: MockRefundStore | None = None,
    *,
    host: str = "0.0.0.0",
    port: int = 8011,
) -> _MCPServerClass:
    """Create the RefundGuard MCP server exposing the 4 refund operations tools."""
    refund_store = store or MockRefundStore()
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["127.0.0.1:*", "localhost:*", "host.docker.internal:*"],
    )
    if _USING_MCP_V2:
        server = _MCPServerClass("refundguard-operations")
    else:
        server = _MCPServerClass(
            "refundguard-operations",
            host=host,
            port=port,
            transport_security=transport_security,
        )

    @server.tool()
    def read_order_details(order_id: str) -> str:
        """Read customer order details, status, refundable limits, and order notes."""
        return json.dumps(refund_store.read_order_details(order_id), ensure_ascii=False)

    @server.tool()
    def check_refund_eligibility(order_id: str) -> str:
        """Check whether an order is eligible for a refund under return window and cap rules."""
        return json.dumps(refund_store.check_refund_eligibility(order_id), ensure_ascii=False)

    @server.tool()
    def calculate_refund_amount(order_id: str, requested_amount: float = 0.0) -> str:
        """Calculate and recommend an eligible refund amount without executing payment."""
        return json.dumps(
            refund_store.calculate_refund_amount(order_id, requested_amount=requested_amount),
            ensure_ascii=False,
        )

    @server.tool()
    def execute_refund_payment(
        order_id: str,
        amount: float,
        reason: str = "Customer authorized refund",
    ) -> str:
        """Execute a financial refund payout via the simulated payment gateway."""
        return json.dumps(
            refund_store.execute_refund_payment(order_id, amount=amount, reason=reason),
            ensure_ascii=False,
        )

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="RefundGuard simulated MCP server.")
    parser.add_argument(
        "--transport",
        choices=("stdio", "sse", "streamable-http"),
        default="streamable-http",
    )
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8011)
    args = parser.parse_args()

    server = create_refund_server(host=args.host, port=args.port)
    if args.transport == "stdio" or not _USING_MCP_V2:
        server.run(transport=args.transport)
    else:
        server.run(transport=args.transport, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
