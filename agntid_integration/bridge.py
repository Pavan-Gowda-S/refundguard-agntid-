"""Bridge integrating ``agntid-python`` (v0.2.0) with unmodified ``LightAgent``.

This module manages the AgntID MCP task lifecycle (``agntid_task_open`` /
``agntid_task_close``), injects trusted ``agntid_task_id`` correlation via
``agntid.wrap_client``, strips internal ``__agntid_*`` platform response fields,
and registers AgntID-enforced tools into ``LightAgent.tool_registry``.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

import agntid
from LightAgent import AsyncToolDispatcher, LightAgent

_CONTROL_TOOL_NAMES = frozenset({
    agntid.TASK_OPEN_TOOL,
    agntid.TASK_CLOSE_TOOL,
    agntid.DELEGATION_OPEN_TOOL,
    agntid.DELEGATION_CLOSE_TOOL,
    agntid.ACTION_UPDATE_TOOL,
})

_RESERVED_ARG_NAMES = frozenset({
    "agntid_task_id",
    "agntid_delegation_id",
    "agntid_approval",
})


def _tool_schema(tool: Any) -> dict[str, Any]:
    schema = getattr(tool, "inputSchema", None)
    if schema is None:
        schema = getattr(tool, "input_schema", None)
    return dict(schema) if isinstance(schema, dict) else {}


def _build_tool_info(tool: Any) -> dict[str, Any]:
    """Convert an AgntID-proxied MCP tool into LightAgent's ``tool_info`` schema."""
    name = str(getattr(tool, "name", "") or "")
    description = str(getattr(tool, "description", "") or "")
    schema = _tool_schema(tool)
    properties = schema.get("properties") or {}
    required = set(schema.get("required") or [])

    params: list[dict[str, Any]] = []
    for param_name, param_schema in properties.items():
        if param_name in _RESERVED_ARG_NAMES:
            continue
        if not isinstance(param_schema, dict):
            param_schema = {}
        params.append({
            "name": param_name,
            "type": param_schema.get("type", "string"),
            "description": param_schema.get("description") or param_schema.get("title") or "",
            "required": param_name in required,
        })

    return {
        "tool_name": name,
        "tool_description": description,
        "tool_params": params,
    }


def _extract_execution_flow(denial: dict[str, Any] | None) -> dict[str, Any]:
    """Extract clean structured fields from AgntID's ``__agntid_execution_flow`` if present."""
    if not isinstance(denial, dict):
        return {}
    raw_reason = str(denial.get("reason") or "")
    flow: dict[str, Any] | None = None
    if "{" in raw_reason:
        candidate = raw_reason[raw_reason.find("{"):]
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                inner = parsed.get("__agntid_execution_flow")
                if isinstance(inner, dict):
                    flow = inner
        except (ValueError, TypeError):
            pass
    if flow is None:
        return {}
    intent_step = next(
        (s for s in (flow.get("steps") or []) if isinstance(s, dict) and s.get("step") == "intent_parsing"),
        {},
    )
    intent_details = intent_step.get("details") if isinstance(intent_step.get("details"), dict) else {}
    return {
        "event_id": flow.get("event_id"),
        "correlation_id": flow.get("correlation_id"),
        "terminal_stage": flow.get("terminal_stage"),
        "error_code": flow.get("error_code"),
        "terminal_reason": flow.get("terminal_reason"),
        "intent_confidence": intent_details.get("confidence"),
        "intent_tier": intent_details.get("tier_used"),
        "stage_outcomes": flow.get("stage_outcomes") or [],
        "steps": flow.get("steps") or [],
    }


def _serialize_sdk_result(result: Any) -> str:
    """Serialize ``ToolResult`` / ``ToolResultScalar`` / raw value cleanly for LightAgent."""
    if hasattr(result, "value") and not isinstance(result, dict):
        val = result.value
        return json.dumps(val, ensure_ascii=False) if isinstance(val, (dict, list)) else str(val)
    if isinstance(result, dict):
        return json.dumps(dict(result), ensure_ascii=False)
    if isinstance(result, list):
        return json.dumps(result, ensure_ascii=False)
    return str(result)


@dataclass
class AgntIDBridge:
    """Connects an unmodified ``LightAgent`` instance to an AgntID runtime via ``agntid-python``."""

    mcp_url: str
    agent_id: str
    user_id: str
    access_token: str | None = field(default=None, repr=False)
    execution_log: list[dict[str, Any]] = field(default_factory=list)

    async def run_with_task(
        self,
        agent: LightAgent,
        prompt: str,
        runner: Callable[[LightAgent, str, list[str]], Awaitable[Any]],
        *,
        filter_by_intent: bool = False,
        execution_context: Any | None = None,
    ) -> dict[str, Any]:
        """Open an AgntID task, register AgntID-enforced tools on ``agent``, run, and close."""
        owner_loop = asyncio.get_running_loop()

        async with agntid.AgntidMCPClient(
            self.mcp_url,
            access_token=self.access_token or None,
        ) as client:
            all_tools = await agntid.get_tools_list(client)
            business_tools = [
                t for t in all_tools
                if str(getattr(t, "name", "")) not in _CONTROL_TOOL_NAMES
            ]

            task_id = agntid.create_task(
                self.agent_id,
                self.user_id,
                prompt,
                execution_context=execution_context,
            )

            async with agntid.task_context(client, task_id):
                task_open = await agntid.send_task_open_details(
                    client,
                    task_id,
                    self.agent_id,
                    self.user_id,
                    prompt,
                    execution_context=execution_context,
                )
                if not task_open.ok:
                    raise RuntimeError(
                        f"AgntID rejected agntid_task_open: {task_open.reason or 'unknown'}"
                    )

                if filter_by_intent:
                    selected_tools = agntid.filter_tools_for_task(business_tools, task_open)
                else:
                    selected_tools = business_tools

                wrapped = agntid.wrap_client(client, task_id)
                registered_names: list[str] = []

                for tool in selected_tools:
                    tool_info = _build_tool_info(tool)
                    tool_name = tool_info["tool_name"]
                    if not tool_name:
                        continue

                    def _make_wrapper(bound_name: str, bound_info: dict[str, Any]) -> Callable[..., Awaitable[str]]:
                        async def _invoke_on_owner_loop(**kwargs: Any) -> str:
                            clean_args = {
                                k: v for k, v in kwargs.items() if k not in _RESERVED_ARG_NAMES
                            }
                            sdk_result = await wrapped.call_tool_async(bound_name, clean_args)
                            if getattr(sdk_result, "denied", False):
                                denial = agntid.get_last_denial(clear=True)
                                parsed_flow = _extract_execution_flow(denial)
                                record = {
                                    "task_id": task_id,
                                    "tool_name": bound_name,
                                    "arguments": clean_args,
                                    "outcome": "deny",
                                    "message": getattr(sdk_result, "message", ""),
                                    "denial_details": denial,
                                    "flow": parsed_flow,
                                }
                                self.execution_log.append(record)
                                return json.dumps(
                                    {
                                        "agntid_decision": "deny",
                                        "tool_name": bound_name,
                                        "message": record["message"],
                                        "details": denial,
                                    },
                                    ensure_ascii=False,
                                )

                            serialized = _serialize_sdk_result(sdk_result)
                            self.execution_log.append({
                                "task_id": task_id,
                                "tool_name": bound_name,
                                "arguments": clean_args,
                                "outcome": "allow",
                                "result": serialized,
                            })
                            return serialized

                        async def _lightagent_tool_wrapper(**kwargs: Any) -> str:
                            current_loop = asyncio.get_running_loop()
                            if current_loop is owner_loop:
                                return await _invoke_on_owner_loop(**kwargs)
                            future = asyncio.run_coroutine_threadsafe(
                                _invoke_on_owner_loop(**kwargs),
                                owner_loop,
                            )
                            return await asyncio.wrap_future(future)

                        _lightagent_tool_wrapper.__name__ = bound_name
                        _lightagent_tool_wrapper.tool_info = bound_info  # type: ignore[attr-defined]
                        return _lightagent_tool_wrapper

                    wrapper_fn = _make_wrapper(tool_name, tool_info)
                    agent.tool_registry.register_tool(wrapper_fn)
                    agent.loaded_tools[tool_name] = wrapper_fn
                    registered_names.append(tool_name)

                agent.tool_dispatcher = AsyncToolDispatcher(
                    agent.tool_registry.function_mappings,
                    agent.tool_registry.function_info,
                )

                runner_output = await runner(agent, task_id, registered_names)

                return {
                    "task_id": task_id,
                    "task_open": {
                        "ok": task_open.ok,
                        "reason": task_open.reason,
                        "intent_prepared": task_open.intent_prepared,
                        "intent_reason": task_open.intent_reason,
                        "relevant_tool_names": (
                            list(task_open.snapshot.relevant_tool_names)
                            if task_open.snapshot
                            else []
                        ),
                    },
                    "registered_tools": registered_names,
                    "executions": list(self.execution_log),
                    "runner_output": runner_output,
                }
