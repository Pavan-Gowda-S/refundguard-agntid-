# RefundGuard — Phase 2: AgntID Integration Preparation Report

**Status:** Repository Prepared — Waiting for Real AgntID Dashboard Configuration & Instructions  
**Prerequisite Discovery Report:** [docs/PHASE2_AGNTID_INTEGRATION_REPORT.md](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/docs/PHASE2_AGNTID_INTEGRATION_REPORT.md)  
**Participant Dashboard:** `https://app.agntid.ai/`  
**Upstream Framework Integrity:** Unmodified (`git diff LightAgent/` is empty)

---

## 1. Reconfirmation of LightAgent MCP Integration Architecture

From [LightAgent/core.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/core.py), [LightAgent/mcp_client_manager.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/mcp_client_manager.py), and [LightAgent/tools.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/tools.py):

- `LightAgent` manages tool registration in `self.tool_registry` (`ToolRegistry`) and executes calls via `self.tool_dispatcher` (`AsyncToolDispatcher`).
- `MCPClientManager` supports `streamable-http` (`streamable_http_client` + `create_mcp_http_client` on installed `mcp==2.3.0`), `sse`, and `stdio`.
- `MCPClientManager.register_mcp_tool()` opens a session, lists tools, registers OpenAI schemas and `_call_tool_wrapper` partials into `ToolRegistry`, and cleans up the session.
- At runtime, `_prepare_tool_call()` runs local LightAgent checks (policy, budget, guardrails, hooks), then `AsyncToolDispatcher.dispatch()` invokes `MCPClientManager.call_tool()` on the configured endpoint.
- Local `SecurityContext` / `CapabilityGate` ([LightAgent/security.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/LightAgent/security.py)) remain strictly local controls and are **not** used to simulate AgntID enforcement.

---

## 2. Clean Configuration Injection Pattern (No Upstream Modification)

Implemented in `attach_mcp_client()` inside [agntid_integration/config.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/agntid_integration/config.py):

1. **Static-Header Path (`credential_provider=None`):**
   - Calls `await agent.setup_mcp(mcp_setting=config.to_mcp_setting(include_headers=True))`.
   - Zero changes to `LightAgent`.
2. **Dynamic-Header / Per-Session Path (`credential_provider` supplied):**
   - Because `LightAgent.setup_mcp()` (`LightAgent/core.py:517`) does not forward `credential_provider` to `MCPClientManager`, `attach_mcp_client()` constructs `MCPClientManager(mcp_setting, agent.tool_registry, credential_provider=credential_provider)`, sets `agent.mcp_setting` and `agent.mcp_client`, and calls `await manager.register_mcp_tool()`.
   - This enables dynamic per-session auth or intent headers on every `_create_session()` call if AgntID requires them, with **zero modifications** to `LightAgent/`.

---

## 3. Proposed Local Configuration & Secret Handling

> **Note:** All environment variable names below are **proposed local placeholders** for preparation only—no AgntID URLs, header names, SDK calls, or policy syntax have been assumed or invented.

- Template: [.env.example](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/.env.example)
- Git ignore protection: [.gitignore](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/.gitignore) excludes `.env` and `.env.*` (except `.env.example`).
- Config loader: [agntid_integration/config.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/agntid_integration/config.py)
  - Loads from process environment (and optionally an uncommitted `.env` file without overriding existing `os.environ` values).
  - Marks `api_token` and `extra_headers` with `repr=False`.
  - Provides `safe_summary()`, which replaces any header key containing `key`, `token`, `secret`, `password`, `auth`, or `credential` with `"[REDACTED]"`.
  - Fails closed (`AgntIDConfigError`) whenever required transport, URL/command, or credentials are missing.

---

## 4. Minimal Harmless MCP Test Tool (`get_demo_status`)

- File: [agntid_integration/demo_mcp_server.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/agntid_integration/demo_mcp_server.py)
- Uses `mcp.server.mcpserver.MCPServer` (verified against installed `mcp==2.3.0`, with `FastMCP` fallback for `<2.0`).
- Exposes a single harmless read-only tool `get_demo_status(component: str = "phase2-connectivity")`, returning a JSON status object with UTC timestamp and no RefundGuard domain logic.
- Supports `--transport stdio`, `--transport sse`, and `--transport streamable-http` (`--host`, `--port`) depending on how AgntID connects to downstream tool servers.

---

## 5. Verification Script (Prepared, Fail-Closed)

- File: [agntid_integration/verify_connection.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/agntid_integration/verify_connection.py)
- Connects **only** to the configured AgntID endpoint (never directly to `demo_mcp_server.py`).
- Prints only `safe_summary()` (redacted headers), attaches `MCPClientManager` to a `LightAgent` instance via `attach_mcp_client()`, checks `agent.get_tools()`, and dispatches `get_demo_status` through `AsyncToolDispatcher` (or full `agent.run()` with `--with-llm`).

### Local Preparation Verification Results
Executed in `.venv`:
1. `python -m agntid_integration.verify_connection` without AgntID configuration:
   - Exited non-zero (`[BLOCKED - NOT CONFIGURED] AGNTID_MCP_TRANSPORT is not set...`) — confirmed fail-closed behavior with zero fake gateway or simulated authorization.
2. Isolated check of `create_demo_server()` and `AgntIDConnectionConfig.safe_summary()`:
   - Confirmed `get_demo_status` tool is registered and returns valid JSON status text.
   - Confirmed `safe_summary()` redacts secret values (`[REDACTED]`).
3. Confirmed `git diff LightAgent/` produces zero changes to upstream LightAgent files.

---

## 6. Pending Steps Before Phase 2 Completion

Phase 2 remains **incomplete** until an AgntID runtime is deployed/connected and we execute one real end-to-end tool call enforced by AgntID with visible decision and audit evidence.

---

## 7. Verified AgntID Console & Documentation Findings (`app.agntid.ai` & `docs.agntid.ai`)

Inspection of the authenticated AgntID Console (`https://app.agntid.ai`) and documentation (`https://docs.agntid.ai`) established the exact architecture (organization currently has 0 Runtimes, 0 Tools, 0 Policies, 0 Agents):

1. **Control Plane vs. Customer-Hosted Runtime:**
   - `https://app.agntid.ai` is the **control plane** (manages Runtimes, Tools, Credentials, Access Policies, Agents, Inspector/Simulator, and Reporting).
   - Agents/MCP clients connect to a **customer-hosted AgntID Runtime** (`achr-runtime`, deployed via Docker Compose; local admin UI on port `8080`, MCP gateway on `http://<runtime-host>:8082/mcp`), paired to the control plane using a one-time Bootstrap Token from `Runtimes -> Add Runtime`.
   - *Local Environment Note:* Neither `docker`, `podman`, nor `wsl` is currently installed on this Windows host, so `achr-runtime` must either be hosted on a machine/VM with Docker or Docker Desktop/WSL must be installed before running the gateway locally.

2. **Transport & Authentication:**
   - Supported MCP client/server transport: **Streamable HTTP** (`/mcp`, e.g., `http://localhost:8082/mcp`). Legacy `/sse` is not supported for remote server URLs.
   - Authentication: Open auth by default; when `Require OAuth` is enabled with an `OAuth Client` credential, clients send `Authorization: Bearer <token>`.

3. **Intent & Task Context Contract (`agntid-python` v0.2.0):**
   - AgntID exposes MCP control tools (`agntid_task_open`, `agntid_task_close`, optional `agntid_delegation_open`/`close`, `agntid_action_update`) on the runtime MCP endpoint.
   - Official Python SDK (`https://github.com/AGNTID-AI/agntid-python.git`, Python `>= 3.10`):
     - `AgntidMCPClient(mcp_url, access_token=...)`
     - `create_task(agent_id, user_id, prompt)` & `send_task_open_details(...)` -> returns `TaskIntentSnapshot`
     - `filter_tools_for_task(visible_tools, task_open)` -> fail-closed tool shortlist
     - `wrap_client(client, task_id)` + `task_context(client, task_id)` -> injects `_task_id` into business tool calls, strips `__agntid_*` metadata from outputs, returns `DenialResult` on policy block, and closes tasks via `agntid_task_close` on exit.
   - **LightAgent Implication:** Because LightAgent's raw `MCPClientManager` does not automatically open/close AgntID tasks or inject `_task_id`, our Phase 2 implementation step should bridge `agntid-python` (`AgntidMCPClient` / `wrap_client`) into LightAgent's `ToolRegistry` without modifying upstream `LightAgent/`.

4. **Downstream Tool Onboarding & Audit Evidence:**
   - Under `Runtimes -> <Runtime> -> Operations -> MCP -> Servers -> Add MCP`, register our harmless `get_demo_status` server (Streamable HTTP URL or local stdio command), then approve its classification under `Access Control -> Tools -> Review Actions` (`Approve Classification` -> auto-creates Baseline Allow Policy; verify `Runtime sync: Applied`).
   - Authoritative allow/deny decisions, `Intent Check`, `Intercept`, `Tool Execution`, and policy reasons appear in `Observe & Validate -> Reporting` (`/reporting`) and `Operations -> MCP -> Access Dashboard`.
