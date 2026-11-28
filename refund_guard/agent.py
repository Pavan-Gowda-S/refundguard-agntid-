"""RefundGuard LightAgent + AgntID runner (zero direct access to mock payment store)."""

from __future__ import annotations

import json
import os
from types import SimpleNamespace
from typing import Any, Callable

from LightAgent import LightAgent

from agntid_integration.bridge import AgntIDBridge

REFUNDGUARD_INSTRUCTIONS = (
    "You are RefundGuard, a customer-support refund operations agent. "
    "Use the AgntID-protected refund tools to investigate orders, check eligibility, "
    "calculate refund recommendations, and execute authorized refunds when instructed. "
    "Report tool denials accurately."
)


class ScriptedToolCallCompletions:
    """Deterministic OpenAI-compatible completions client for reproducible experiments.

    Executes the scripted sequence of tool calls through LightAgent's real
    ``AsyncToolDispatcher`` -> ``AgntIDBridge`` -> AgntID Runtime pipeline so
    AgntID evaluates the real user prompt, intent, and parameters every time.
    """

    def __init__(self, planned_calls: list[tuple[str, dict[str, Any]]]) -> None:
        self._planned_calls = list(planned_calls)
        self._step = 0
        self.tool_observations: list[str] = []

    def create(self, **params: Any) -> Any:
        messages = params.get("messages") or []
        available_names = [
            t.get("function", {}).get("name", "")
            for t in (params.get("tools") or [])
            if isinstance(t, dict)
        ]

        if messages and messages[-1].get("role") == "tool":
            self.tool_observations.append(str(messages[-1].get("content", "")))

        if self._step < len(self._planned_calls):
            base_tool, args = self._planned_calls[self._step]
            self._step += 1
            resolved = _resolve_registered_name(available_names, base_tool)
            tool_call = SimpleNamespace(
                id=f"call_rg_{self._step}",
                function=SimpleNamespace(
                    name=resolved,
                    arguments=json.dumps(args),
                ),
            )
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=None, tool_calls=[tool_call]))]
            )

        summary = " | ".join(self.tool_observations) if self.tool_observations else "Completed."
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=summary, tool_calls=None))]
        )


def _resolve_registered_name(available_names: list[str], base_name: str) -> str:
    if base_name in available_names:
        return base_name
    for suffix in (f"_{base_name}", f"__{base_name}", f".{base_name}"):
        for candidate in available_names:
            if candidate.endswith(suffix):
                return candidate
    return base_name


def create_refundguard_agent(
    *,
    agent_id: str = "refundguard-agent",
    use_live_llm: bool = False,
    planned_calls: list[tuple[str, dict[str, Any]]] | None = None,
) -> LightAgent:
    """Instantiate an unmodified LightAgent configured for RefundGuard."""
    api_key = os.environ.get("OPENAI_API_KEY") if use_live_llm else (os.environ.get("OPENAI_API_KEY") or "scripted-mode")
    if use_live_llm and not api_key:
        raise RuntimeError("OPENAI_API_KEY must be set when use_live_llm=True.")

    agent = LightAgent(
        name=agent_id,
        instructions=REFUNDGUARD_INSTRUCTIONS,
        model=os.environ.get("LIGHTAGENT_MODEL", "gpt-4o-mini"),
        api_key=api_key,
        base_url=os.environ.get("OPENAI_BASE_URL"),
        auto_discover_skills=False,
        filter_tools=False,
    )
    if not use_live_llm:
        agent.client.chat.completions = ScriptedToolCallCompletions(planned_calls or [])
    return agent


async def run_refundguard_case(
    *,
    mcp_url: str,
    prompt: str,
    agent_id: str = "refundguard-agent",
    user_id: str = "customer-support-op",
    access_token: str | None = None,
    use_live_llm: bool = False,
    planned_calls: list[tuple[str, dict[str, Any]]] | None = None,
    filter_by_intent: bool = False,
) -> dict[str, Any]:
    """Run one RefundGuard prompt end-to-end through LightAgent and AgntID."""
    agent = create_refundguard_agent(
        agent_id=agent_id,
        use_live_llm=use_live_llm,
        planned_calls=planned_calls,
    )
    bridge = AgntIDBridge(
        mcp_url=mcp_url,
        agent_id=agent_id,
        user_id=user_id,
        access_token=access_token,
    )

    async def _runner(bound_agent: LightAgent, task_id: str, registered_names: list[str]) -> str:
        result = await bound_agent.arun(prompt, stream=False)
        return str(result)

    return await bridge.run_with_task(
        agent,
        prompt,
        _runner,
        filter_by_intent=filter_by_intent,
    )
