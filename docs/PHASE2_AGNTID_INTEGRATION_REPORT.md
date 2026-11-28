# RefundGuard — Phase 2: AgntID Integration Discovery Report

**Status:** Discovery Complete — Blocked on Real AgntID Integration Details  
**Category:** 02 — Best Intent Exploration  
**Framework:** LightAgent v1.0.0 (unmodified upstream) · **MCP SDK:** `mcp==2.3.0` (verified in `.venv`)

---

## 1. Relevant LightAgent Files and Classes

All findings below are verified directly from the installed repository without modifying upstream framework code:

| File | Key Symbol(s) | Role in MCP & Security Path |
| --- | --- | --- |
| [LightAgent/core.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/core.py) | `LightAgent` (`setup_mcp`, `_prepare_tool_call`, `_run_non_stream_logic`, `_run_stream_logic`, `invoke_capability`) | Initializes `ToolRegistry`, `AsyncToolDispatcher`, `AgentRuntime`, and `CapabilityRegistry`; runs local pre-tool checks before dispatching tool calls. |
| [LightAgent/mcp_client_manager.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/mcp_client_manager.py) | `MCPClientManager` (`_create_session`, `register_mcp_tool`, `call_tool`, `refresh_tools`, `cleanup`) | Manages MCP client sessions (`stdio`, `sse`, `streamable-http`), fetches schemas via `list_tools()`, registers wrappers into `ToolRegistry`, and executes remote `call_tool()`. |
| [LightAgent/tools.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/tools.py) | `ToolRegistry`, `AsyncToolDispatcher` | Stores tool metadata, OpenAI function schemas, and Python callables/MCP wrappers; validates parameter presence/types and dispatches tool calls. |
| [LightAgent/security.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/security.py) | `SecurityContext`, `ApprovalToken`, `ProviderManifest`, `CapabilityGate` | Immutable, narrowing-only local runtime identity & permission snapshot (`PermissionSet`, `resources`, `network_allowed`, `sandbox_required`, `deadline`) and fail-closed authorization gate with SHA-256 `arguments_digest` auditing. |
| [LightAgent/capabilities.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/capabilities.py) | `PermissionSet`, `PolicyEngine`, `PolicyRequest`, `PolicyDecision`, `CapabilityRegistry`, `ToolProviderAdapter` | Local capability registry and ordered fail-closed policy evaluation (`PolicyEngine`) for in-process `CapabilityRegistry.invoke()` and `_prepare_tool_call()`. |
| [LightAgent/runtime.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/runtime.py) | `AgentRuntime` (`open_session`) | Binds an optional `SecurityContext` to an active session (`RuntimeContext`) and records session audit events. |
| [LightAgent/knowledge.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/knowledge.py) | `MCPProviderAdapter` | Optional `BaseCapabilityProvider` adapter exposing `mcp.<tool_name>` capabilities for `CapabilityRegistry.invoke()` (not auto-registered by `LightAgent`). |
| [mcp/lightagent_mcp_settings.json](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/mcp/lightagent_mcp_settings.json) | `mcpServers` config | Reference JSON structure for stdio and SSE MCP server definitions. |
| [docs/tools.md](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/docs/tools.md) | MCP Integration & `Streamable HTTP` docs | Documents `mcpServers` keys, `transport` selection, literal header behavior, and `LA-TOOL` error codes. |

---

## 2. How LightAgent's MCP & Security Components Work

### A. `MCPClientManager` Configuration
`MCPClientManager(config: dict, tool_registry: ToolRegistry, credential_provider: Any = None)` reads a `config` dictionary structured as:
```python
{
    "mcpServers": {
        "<server_name>": {
            # Transport selection:
            # - "streamable-http" / "streamable_http" / "http" -> Streamable HTTP
            # - "url" without Streamable HTTP transport -> SSE
            # - "command" + "args" (+ optional "env") -> stdio
            "transport": "...",
            "url": "...",
            "headers": {...},            # sent literally; no env-var interpolation
            "namespace": "...",          # optional tool name prefix
            "namespace_tools": True,     # forces <namespace>__<tool_name>
            "reconnect_attempts": 1,     # retry count for transient call_tool failures
            "disabled": False,
        }
    }
}
```
**Key framework finding:** `LightAgent.setup_mcp(mcp_setting=...)` (`LightAgent/core.py:508-519`) constructs `MCPClientManager(self.mcp_setting, self.tool_registry)` **without** forwarding a `credential_provider`. If dynamic per-session/per-request headers are required (e.g., short-lived tokens or dynamic intent headers), our integration layer can instantiate `MCPClientManager(..., credential_provider=...)` directly and bind `agent.mcp_client` before calling `register_mcp_tool()`, without modifying upstream `LightAgent/core.py`.

### B. MCP Tool Registration & Invocation Flow
1. **Discovery & Registration (`MCPClientManager.register_mcp_tool`)**:
   - Opens a short-lived `ClientSession` for each enabled server via `AsyncExitStack` and calls `await session.initialize()`.
   - Calls `await session.list_tools()`, parses each tool's schema (`input_schema` in `mcp==2.3.0`, `inputSchema` in 1.x), and registers an OpenAI function schema + `_call_tool_wrapper` partial into `ToolRegistry`.
   - Closes the session immediately (`await self.cleanup()`).
2. **Runtime Dispatch (`LightAgent._run_non_stream_logic` / `_run_stream_logic`)**:
   - The LLM selects an MCP tool and emits JSON arguments.
   - `LightAgent._prepare_tool_call()` runs **local** LightAgent checks: cancellation, unsafe-Python sandbox check, local `PolicyEngine.evaluate_sync()` for `tool.<tool_name>`, `BudgetManager.consume()`, `tool_guardrails`, and `before_tool_call` hooks.
   - `AsyncToolDispatcher.dispatch()` validates required parameters and basic types, then awaits `MCPClientManager._call_tool_wrapper()` -> `MCPClientManager.call_tool()`.
   - `MCPClientManager.call_tool()` creates a fresh `ClientSession` (re-invoking `credential_provider` if configured), calls `session.list_tools()`, checks required fields, executes `await session.call_tool(tool_name, arguments)`, cleans up the session, and returns `{"server": ..., "tool": ..., "result": result.content[0].text}`.
   - `LightAgent` passes the result through `after_tool_result` hooks and feeds it back to the LLM.

### C. `SecurityContext` and `CapabilityGate`
- `SecurityContext` (`LightAgent/security.py:70-204`) is a frozen, narrowing-only identity and permission snapshot (`user_id`, `tenant_id`, `project_id`, `session_id`, `run_id`, `task_id`, `attempt_id`, `agent_id`, `parent_agent_id`, `PermissionSet`, `resources`, `network_allowed`, `sandbox_required`, `deadline`, `approval_token_ids`, `metadata`).
- `CapabilityGate` (`LightAgent/security.py:375-483`) enforces local constraints (`expired`, `resources`, `network_allowed`, `sandbox_required`, `ApprovalToken` verification, and `PolicyEngine`) and emits `"capability.gate"` audit records with canonical argument digests.
- **Crucial boundary for Category 02:** `SecurityContext`, `CapabilityGate`, `PolicyEngine`, `tool_guardrails`, and `hooks` are **local in-process LightAgent controls**. They must **not** be used to simulate or substitute for AgntID decisions. Consequential tool execution must be evaluated by the external/real **AgntID** enforcement path before reaching the tool implementation.

### D. Supported Transports & Authentication in Installed Version (`mcp==2.3.0`)
Verified in `.venv`:
- **Installed SDK:** `mcp==2.3.0`.
- **Transports supported by `MCPClientManager`:**
  1. **Streamable HTTP** (`"streamable-http"` / `"streamable_http"` / `"http"`): Uses `mcp.client.streamable_http.streamable_http_client` + `create_mcp_http_client` (`streamablehttp_client` from 1.x is `None` in `mcp==2.3.0`, and `MCPClientManager` already handles the 2.x branch).
  2. **SSE** (`"url"` without Streamable HTTP `transport`): Uses `mcp.client.sse.sse_client(url=..., headers=...)`.
  3. **Stdio** (`"command"`, `"args"`, optional `"env"`): Uses `mcp.client.stdio.stdio_client`.
- **Authentication supported by `MCPClientManager`:**
  1. Static HTTP headers (`config["headers"]`) passed on SSE / Streamable HTTP connections.
  2. Dynamic HTTP headers via `MCPClientManager(..., credential_provider=...)` (sync or async callable/object `.headers(server_name, config)` called on every `_create_session()`).
  3. Environment variables (`config["env"]`) for `stdio` child processes.
  - *Note:* Built-in interactive OAuth/PKCE client flows are not integrated in `MCPClientManager`.

---

## 3. Exact AgntID Information Still Required from the Organisers

Before implementing any AgntID code or configuration, we need the official hackathon documentation / credentials for:

1. **AgntID Enforcement Topology & Endpoint**
   - Does AgntID act as a hosted/local **MCP Gateway/Proxy** (where LightAgent connects to an AgntID MCP URL or stdio command), or as an **SDK/PEP** (`agntid-python`) invoked by/wrapping the MCP server or tool call?
   - Exact gateway URL or local proxy command, and the required MCP transport (`streamable-http`, `sse`, or `stdio`).
2. **Authentication & Credentials**
   - Exact authentication mechanism (e.g., Bearer token, API key header, signed JWT, mTLS, or OAuth token).
   - Exact header name(s) / environment configuration expected by AgntID (do not assume header names).
   - Valid hackathon credentials / tenant / agent identity registration details.
3. **Intent & Context Passing Contract**
   - How AgntID receives the user's request/intent, task context, and agent identity on each tool invocation (e.g., HTTP headers via `credential_provider`, MCP `_meta` / context parameters, or an AgntID SDK wrapper/session call).
   - Whether `MCPClientManager`'s fixed tool argument schema (`session.call_tool(tool_name, arguments)`) must remain clean while intent/identity travel out-of-band (headers / `_meta` / SDK context).
4. **Tool Onboarding & Policy Definition**
   - How our downstream MCP test tool server is registered behind AgntID (control-plane registration vs. local SDK wrapping).
   - Official policy format/UI/API for configuring allow/deny/constrain rules.
5. **Audit & Decision Evidence Format**
   - Where and how AgntID returns/records the authoritative decision (`allow`, `deny`, `constrain`), reasoning, and audit ID (e.g., AgntID dashboard/observatory, API endpoint, response payload/headers, or SDK return object).

---

## 4. Proposed Connection Architecture (Pending Organiser Specs)

To ensure **zero bypass** of AgntID while keeping upstream LightAgent unmodified:

```
+-------------------------------------------------------------------+
| LightAgent (Unmodified Upstream)                                  |
|  - Receives User Prompt / Task Context                            |
|  - AsyncToolDispatcher -> MCPClientManager                        |
|  - (Optional) credential_provider / SecurityContext for metadata  |
+-------------------------------------------------------------------+
                                 |
          MCP (Streamable HTTP / SSE / stdio + Auth Headers)
                                 v
+-------------------------------------------------------------------+
| AgntID Runtime Enforcement Layer (Gateway / Proxy / PEP)          |
|  - Authenticates Agent Identity                                   |
|  - Evaluates Task Intent, Permissions & Action Parameters         |
|  - Records Immutable Audit Trail (Allow / Deny / Constrain)       |
+-------------------------------------------------------------------+
                 |                                   |
           [ALLOW / CONSTRAIN]                    [DENY]
                 v                                   v
+---------------------------------+   +-----------------------------+
| Harmless Test MCP Tool Server   |   | Action Blocked Before Tool  |
| (Bound/Reachable Only via       |   | Execution; Decision Logged  |
|  AgntID Enforcement Path)       |   +-----------------------------+
+---------------------------------+
```

**Design safeguards:**
- LightAgent will hold **only** the AgntID-facing endpoint/credentials, never direct unguarded credentials or routes to consequential tools.
- If `MCPClientManager` requires dynamic per-turn headers (e.g., ephemeral tokens or intent headers), we will supply a `credential_provider` at the application wrapper layer rather than editing `LightAgent/core.py`.
- Note on `MCPClientManager` parameter schema: `MCPClientManager.call_tool()` passes `arguments` directly to `session.call_tool(tool_name, arguments)`. If AgntID requires out-of-band intent/context headers, `credential_provider` supplies them without polluting LLM tool schemas.

---

## 5. Minimal Test Plan for One Harmless Tool Invocation

Once real AgntID instructions and credentials are provided, Phase 2 verification will execute this single-tool smoke test (before writing any RefundGuard logic):

1. **Tool under test:** Expose a single harmless, read-only test MCP tool (e.g., `echo_ping(message: str)` or `get_server_status()`).
2. **Wiring:**
   - Register/wrap the harmless tool strictly behind the real AgntID enforcement path (no direct unproxied connection from LightAgent).
   - Configure `MCPClientManager` in a standalone Phase 2 verification script (not modifying `LightAgent/`) using the exact AgntID transport, URL/command, and auth headers/env vars.
3. **Execution:**
   - Run `register_mcp_tool()` to verify tool discovery through AgntID.
   - Trigger one harmless invocation via `LightAgent` (`agent.run(...)` or dispatcher) and, if supported by an AgntID rule, one negative/denied invocation of the same tool.
4. **Required Completion Evidence:**
   - Tool call reaches AgntID *before* reaching the underlying tool handler (verified via AgntID audit log/decision ID + underlying server log).
   - Captured AgntID decision (`allow` / `deny`), policy/intent evaluation record, and actual tool output.
   - No raw secrets printed in logs or artifacts.

---

## 6. Blockers

| Blocker | Impact | Required Action to Unblock |
| --- | --- | --- |
| **Missing AgntID Connection Instructions & Endpoint** | Cannot configure `mcpServers` URL/command, transport, or auth headers without guessing. | Obtain official AgntID hackathon guide / gateway URL / SDK instructions from organisers. |
| **Missing AgntID Credentials / Sandbox Access** | Cannot authenticate to AgntID to execute a real tool evaluation. | Obtain hackathon API key, agent identity token, or tenant access. |
| **Unknown Intent/Context Delivery Contract** | Cannot verify yet whether `LightAgent.setup_mcp()` (static headers) suffices or if direct `MCPClientManager(..., credential_provider=...)` / MCP `_meta` / `agntid-python` wrapper is needed. | Confirm how AgntID ingests task intent and agent identity. |
