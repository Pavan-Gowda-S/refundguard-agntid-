"""Phase 2 AgntID connection verification script using ``AgntIDBridge`` + ``LightAgent``.

Fails closed when ``AGNTID_MCP_URL`` is not configured. Never connects directly
to ``demo_mcp_server.py``; all calls route through the AgntID Runtime gateway.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any

from LightAgent import LightAgent

from agntid_integration.bridge import AgntIDBridge
from agntid_integration.config import AgntIDConfigError, load_agntid_config


def _resolve_tool_name(registered_names: list[str], target_tool: str) -> str | None:
    if target_tool in registered_names:
        return target_tool
    for suffix in (f"_{target_tool}", f"__{target_tool}", f".{target_tool}"):
        for name in registered_names:
            if name.endswith(suffix):
                return name
    return None


async def verify_agntid_connection(
    *,
    with_llm: bool = False,
    tool_name: str = "get_demo_status",
    filter_by_intent: bool = False,
) -> int:
    try:
        config = load_agntid_config()
    except AgntIDConfigError as exc:
        print(f"[BLOCKED - NOT CONFIGURED] {exc}", file=sys.stderr)
        return 2

    if not config.url:
        print("[BLOCKED - NOT CONFIGURED] AGNTID_MCP_URL is required for AgntidMCPClient.", file=sys.stderr)
        return 2

    print("AgntID Configuration Summary (secrets redacted):")
    print(json.dumps(config.safe_summary(), indent=2))

    llm_api_key = (
        os.environ.get("OPENAI_API_KEY")
        if with_llm
        else (os.environ.get("OPENAI_API_KEY") or "unused-for-dispatch")
    )
    if with_llm and not llm_api_key:
        print("[BLOCKED] OPENAI_API_KEY must be set when running with --with-llm.", file=sys.stderr)
        return 2

    agent_id = (os.environ.get("AGNTID_AGENT_ID") or "refundguard-phase2-probe").strip()
    user_id = (os.environ.get("AGNTID_USER_ID") or "phase2-operator").strip()
    prompt = f"Check the harmless demo server status using {tool_name}."

    agent = LightAgent(
        name=agent_id,
        model=os.environ.get("LIGHTAGENT_MODEL", "gpt-4o-mini"),
        api_key=llm_api_key,
        base_url=os.environ.get("OPENAI_BASE_URL"),
        auto_discover_skills=False,
    )

    bridge = AgntIDBridge(
        mcp_url=config.url,
        agent_id=agent_id,
        user_id=user_id,
        access_token=config.api_token,
    )

    async def _run_probe(bound_agent: LightAgent, task_id: str, registered_names: list[str]) -> Any:
        print(f"AgntID task opened: {task_id}")
        print(f"Registered business tools on LightAgent: {registered_names}")
        resolved = _resolve_tool_name(registered_names, tool_name)
        if not resolved:
            raise LookupError(
                f"Expected tool `{tool_name}` was not exposed by AgntID gateway `{config.url}`. "
                f"Visible tools: {registered_names}"
            )
        if with_llm:
            return await bound_agent.arun(
                f"Call `{resolved}` with component='phase2-verification' and report the result.",
                stream=False,
            )
        return await bound_agent.tool_dispatcher.dispatch(
            resolved,
            {"component": "phase2-verification"},
        )

    try:
        report = await bridge.run_with_task(
            agent,
            prompt,
            _run_probe,
            filter_by_intent=filter_by_intent,
        )
    except LookupError as exc:
        print(f"[FAILED - TOOL NOT EXPOSED] {exc}", file=sys.stderr)
        return 1

    print("AgntID Bridge Execution Report:")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("Next step: Verify the corresponding Reporting event in https://app.agntid.ai/reporting.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify real AgntID MCP connection via agntid-python + LightAgent.")
    parser.add_argument(
        "--with-llm",
        action="store_true",
        help="Invoke via full LightAgent.arun() LLM loop (requires OPENAI_API_KEY).",
    )
    parser.add_argument(
        "--tool",
        default="get_demo_status",
        help="Target harmless MCP tool name to invoke (default: get_demo_status).",
    )
    parser.add_argument(
        "--filter-by-intent",
        action="store_true",
        help="Apply agntid.filter_tools_for_task() strict shortlisting (requires portal intent engine).",
    )
    args = parser.parse_args()
    exit_code = asyncio.run(
        verify_agntid_connection(
            with_llm=args.with_llm,
            tool_name=args.tool,
            filter_by_intent=args.filter_by_intent,
        )
    )
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
