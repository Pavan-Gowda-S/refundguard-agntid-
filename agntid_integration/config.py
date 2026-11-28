"""Environment-backed configuration and clean LightAgent MCP injection helpers.

Note:
    This module defines a *proposed* local configuration schema pending real
    AgntID dashboard specifications. It does not invent AgntID endpoints,
    headers, or policy syntax, and fails closed if real settings are absent.
"""

from __future__ import annotations

import json
import os
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from LightAgent.mcp_client_manager import MCPClientManager

_SENSITIVE_KEY_MARKERS = ("key", "token", "secret", "password", "auth", "credential")
_SUPPORTED_TRANSPORTS = frozenset({"streamable-http", "streamable_http", "http", "sse", "stdio"})


class AgntIDConfigError(ValueError):
    """Raised when required real AgntID configuration is missing or invalid."""


def load_dotenv_into_env(dotenv_path: str | os.PathLike[str] = ".env") -> bool:
    """Load simple KEY=VALUE lines from an uncommitted .env file without overriding os.environ."""
    path = Path(dotenv_path)
    if not path.is_file():
        return False
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)
    return True


def _redact_mapping(mapping: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy of mapping with sensitive header/secret values redacted."""
    redacted: dict[str, Any] = {}
    for key, value in mapping.items():
        if any(marker in key.lower() for marker in _SENSITIVE_KEY_MARKERS):
            redacted[key] = "[REDACTED]"
        else:
            redacted[key] = value
    return redacted


@dataclass(frozen=True)
class AgntIDConnectionConfig:
    """Validated local representation of an external AgntID MCP endpoint."""

    server_name: str
    transport: str
    url: str | None = None
    command: str | None = None
    args: tuple[str, ...] = field(default_factory=tuple)
    auth_header_name: str | None = None
    auth_header_prefix: str = ""
    api_token: str | None = field(default=None, repr=False)
    extra_headers: dict[str, str] = field(default_factory=dict, repr=False)
    namespace: str = "agntid"
    namespace_tools: bool = True
    reconnect_attempts: int = 1

    def build_headers(self) -> dict[str, str]:
        """Build literal HTTP headers without logging or exposing secrets."""
        headers = dict(self.extra_headers)
        if self.auth_header_name and self.api_token:
            prefix = f"{self.auth_header_prefix} " if self.auth_header_prefix else ""
            headers[self.auth_header_name] = f"{prefix}{self.api_token}"
        return headers

    def to_mcp_setting(self, *, include_headers: bool = True) -> dict[str, Any]:
        """Convert to LightAgent's ``mcpServers`` dictionary structure."""
        server_cfg: dict[str, Any] = {
            "disabled": False,
            "namespace": self.namespace,
            "namespace_tools": self.namespace_tools,
            "reconnect_attempts": self.reconnect_attempts,
        }
        if self.transport == "stdio":
            server_cfg["command"] = self.command
            server_cfg["args"] = list(self.args)
        else:
            server_cfg["url"] = self.url
            if self.transport != "sse":
                server_cfg["transport"] = self.transport
            if include_headers:
                headers = self.build_headers()
                if headers:
                    server_cfg["headers"] = headers
        return {"mcpServers": {self.server_name: server_cfg}}

    def safe_summary(self) -> dict[str, Any]:
        """Return a secret-safe diagnostic summary suitable for logs and reports."""
        return {
            "server_name": self.server_name,
            "transport": self.transport,
            "url": self.url,
            "command": self.command,
            "args": list(self.args),
            "token_configured": bool(self.api_token),
            "auth_header_name": self.auth_header_name,
            "headers": _redact_mapping(self.build_headers()),
            "namespace": self.namespace,
        }


def load_agntid_config(
    env: Mapping[str, str] | None = None,
    *,
    dotenv_path: str | os.PathLike[str] | None = ".env",
) -> AgntIDConnectionConfig:
    """Load and fail-closed validate AgntID endpoint settings from environment variables."""
    if env is None:
        if dotenv_path is not None:
            load_dotenv_into_env(dotenv_path)
        env = os.environ

    server_name = (env.get("AGNTID_SERVER_NAME") or "agntid-gateway").strip()
    transport = (env.get("AGNTID_MCP_TRANSPORT") or "").strip().lower()
    if not transport:
        raise AgntIDConfigError(
            "AGNTID_MCP_TRANSPORT is not set. Supply the real transport from AgntID specs "
            "(one of: streamable-http, sse, stdio)."
        )
    if transport not in _SUPPORTED_TRANSPORTS:
        raise AgntIDConfigError(
            f"Unsupported AGNTID_MCP_TRANSPORT `{transport}`. Expected one of: {sorted(_SUPPORTED_TRANSPORTS)}."
        )

    url = (env.get("AGNTID_MCP_URL") or "").strip() or None
    command = (env.get("AGNTID_STDIO_COMMAND") or "").strip() or None
    raw_args = (env.get("AGNTID_STDIO_ARGS") or "").strip()
    args = tuple(shlex.split(raw_args)) if raw_args else ()

    if transport == "stdio":
        if not command:
            raise AgntIDConfigError("AGNTID_STDIO_COMMAND is required when AGNTID_MCP_TRANSPORT=stdio.")
    else:
        if not url:
            raise AgntIDConfigError(
                "AGNTID_MCP_URL is not set. Supply the real AgntID gateway URL before running verification."
            )

    auth_header_name = (env.get("AGNTID_AUTH_HEADER_NAME") or "").strip() or (
        "Authorization" if (env.get("AGNTID_ACCESS_TOKEN") or "").strip() else None
    )
    auth_header_prefix = (env.get("AGNTID_AUTH_HEADER_PREFIX") or "").strip() or (
        "Bearer" if (env.get("AGNTID_ACCESS_TOKEN") or "").strip() else ""
    )
    api_token = (
        (env.get("AGNTID_ACCESS_TOKEN") or "").strip()
        or (env.get("AGNTID_API_TOKEN") or "").strip()
        or None
    )

    if api_token and not auth_header_name:
        raise AgntIDConfigError(
            "AGNTID_AUTH_HEADER_NAME is not set. Specify the exact header name required by AgntID."
        )

    extra_headers: dict[str, str] = {}
    raw_extra = (env.get("AGNTID_EXTRA_HEADERS_JSON") or "").strip()
    if raw_extra:
        try:
            parsed = json.loads(raw_extra)
        except json.JSONDecodeError as exc:
            raise AgntIDConfigError("AGNTID_EXTRA_HEADERS_JSON must be valid JSON.") from exc
        if not isinstance(parsed, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
        ):
            raise AgntIDConfigError("AGNTID_EXTRA_HEADERS_JSON must be a JSON object of string key/value pairs.")
        extra_headers = parsed

    return AgntIDConnectionConfig(
        server_name=server_name,
        transport=transport,
        url=url,
        command=command,
        args=args,
        auth_header_name=auth_header_name,
        auth_header_prefix=auth_header_prefix,
        api_token=api_token,
        extra_headers=extra_headers,
    )


def build_mcp_setting(config: AgntIDConnectionConfig, *, include_headers: bool = True) -> dict[str, Any]:
    """Return LightAgent-compatible ``mcpServers`` dictionary for ``config``."""
    return config.to_mcp_setting(include_headers=include_headers)


async def attach_mcp_client(
    agent: Any,
    config: AgntIDConnectionConfig,
    *,
    credential_provider: Callable[[str, dict[str, Any]], Any] | None = None,
) -> MCPClientManager:
    """Attach AgntID MCP config cleanly to an unmodified ``LightAgent`` instance.

    If ``credential_provider`` is omitted, delegates directly to ``agent.setup_mcp(...)``.
    If ``credential_provider`` is provided (e.g., for dynamic per-session auth or intent headers),
    instantiates ``MCPClientManager`` directly and binds ``agent.mcp_client`` without altering
    upstream ``LightAgent/core.py``.
    """
    if credential_provider is None:
        mcp_setting = build_mcp_setting(config, include_headers=True)
        await agent.setup_mcp(mcp_setting=mcp_setting)
        return agent.mcp_client

    mcp_setting = build_mcp_setting(config, include_headers=False)
    agent.mcp_setting = mcp_setting
    manager = MCPClientManager(
        mcp_setting,
        agent.tool_registry,
        credential_provider=credential_provider,
    )
    agent.mcp_client = manager
    registered = await manager.register_mcp_tool()
    if not registered:
        raise RuntimeError(
            f"Failed to register any MCP tools from `{config.server_name}`; "
            f"diagnostics: {manager.last_mcp_errors}"
        )
    return manager
