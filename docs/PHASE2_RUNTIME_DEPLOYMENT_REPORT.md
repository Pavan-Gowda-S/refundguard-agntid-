# RefundGuard — Phase 2: AgntID Runtime Deployment & End-to-End Verification Report

**Status:** Phase 2 COMPLETE — Real Tool Invocation Evaluated, Executed, and Audited Through AgntID  
**Upstream Framework Integrity:** Unmodified (`git diff LightAgent/` is empty)  
**No RefundGuard Business Logic Added:** Deferred to Phase 3

---

## 1. Runtime Deployment & Pairing Evidence (Tasks 1–6)

1. **Official Compose File:** Downloaded from `https://raw.githubusercontent.com/AGNTID-AI/agntid-python/main/docker-compose.yml` (v2.0.0) into [agntid_runtime/docker-compose.yml](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/agntid_runtime/docker-compose.yml).
   - **Image:** `ghcr.io/agntid-ai/achr-runtime:main`
   - **Container:** `agntid_runtime-achr-runtime-1`
   - **Ports:** `8080:8080` (Runtime Local UI, `/health`, `/ready`), `8082:8000` (MCP Streamable HTTP gateway `http://localhost:8082/mcp`)
2. **Pairing with AgntID Console (`https://app.agntid.ai`):**
   - Paired via one-time Bootstrap Token (never logged or committed).
   - **Runtime ID:** `c7cdc1b8-d053-4686-a1c1-ee183271ce9f`
   - **Control-Plane Status:** `Active` / `Healthy`, `5 of 5 setup milestones complete`, `Protection Profile: Default: Medium`, `MTLS STATUS: Active`.
   - **Local Readiness (`http://localhost:8080/ready`):** `status: "ready"`, `mcp.enabled: true`, `mcp.ready: true`.

---

## 2. Harmless Test Tool Registration & Approval (Tasks 7–8)

1. **Test MCP Server:** [agntid_integration/demo_mcp_server.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/agntid_integration/demo_mcp_server.py) running on `http://0.0.0.0:8010/mcp` (Streamable HTTP with `TransportSecuritySettings` allowing `host.docker.internal:*`).
2. **Portal Registration (`Operations -> Connectivity -> MCP -> Servers -> Add MCP`):**
   - Server Name: `demo-status`
   - URL: `http://host.docker.internal:8010/mcp` (`Streamable HTTP`, `Auth: none`)
   - Catalog Acknowledgement: `Catalog verified` (`Tools: 1`, `Catalog: ffaa2777e21e`, `Execution observed`).
3. **Classification Approval (`Access Control -> Tools -> Review Actions`):**
   - Tool: `demo-status.get_demo_status` (`READ` / `LOW`)
   - Approved in AgntID Console; auto-generated signed Baseline Allow Policy (`policy_id: l03qmrxs4sdl`, `agntid.tools.demo_status.get_demo_status`, `RS256` signature verified, OPA bundle `1.1.0-67e0a74e865202eb` synced to runtime).

---

## 3. `agntid-python` + `LightAgent` Integration (Task 9)

- **SDK Installed in `.venv`:** `agntid-sdk==0.2.0` (from `https://github.com/AGNTID-AI/agntid-python.git`, with `mcp==1.30.0`, `fastmcp==2.14.7`).
- **Integration Bridge:** [agntid_integration/bridge.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/agntid_integration/bridge.py) (`AgntIDBridge`) + [agntid_integration/verify_connection.py](file:///C:/Users/Pavan%20Gowda%20S/OneDrive/Desktop/Projects/lightagent/agntid_integration/verify_connection.py).
  - Opens an AgntID task (`agntid.create_task` + `agntid.send_task_open_details`), registers runtime-exposed business tools into `LightAgent.tool_registry` (stripping internal `agntid_*` control tools and `agntid_task_id`/`agntid_delegation_id`/`agntid_approval` parameters from LLM-facing schemas), routes every call through `agntid.wrap_client(client, task_id).call_tool_async(...)`, preserves event-loop affinity across `LightAgent.arun()` threads via `asyncio.run_coroutine_threadsafe`, and closes the task via `agntid.task_context`.
  - Upstream `LightAgent/` code remains **100% unmodified**.

---

## 4. Real MCP Execution & Authoritative AgntID Audit Evidence (Tasks 10–11)

Executed via:
```powershell
$env:AGNTID_MCP_TRANSPORT='streamable-http'
$env:AGNTID_MCP_URL='http://localhost:8082/mcp'
.\.venv\Scripts\python.exe -m agntid_integration.verify_connection --tool get_demo_status
```

### A. Client / `LightAgent` Bridge Output
- **Task ID:** `c4eb6e94-c6cf-446b-b118-64dbe4a5645e`
- **Task Open:** `ok: true`, `intent_prepared: true`, `relevant_tool_names: ["demo-status_get_demo_status"]`
- **Tool Executed:** `demo-status_get_demo_status` with `{"component": "phase2-verification"}`
- **Outcome:** `allow`
- **Returned Result (via AgntID):** `{"answer": "The demo server status is ok for phase2-verification.", "approved_facts": ["The demo server status is ok for phase2-verification."], "completed_task_ids": ["t1"], "pending_task_ids": []}`

### B. Runtime Container Logs (`achr-runtime-1`)
- `08:53:35` — `task_opened task_id=c4eb6e94-c6cf-446b-b118-64dbe4a5645e agent_id=refundguard-phase2-probe user_id=phase2-operator`
- `08:53:38` — `tool_scope_gate_allowed tool=demo-status.get_demo_status ... profile=READ_WRITE`
- `08:53:38` — `Event: tool.interception | Result: success | Message: Tool call intercepted: demo-status.get_demo_status`
- `08:53:39` — `Intent engine decision: passed (requested=contextual used=contextual outcome=allow confidence=0.94, correlation_id=corr-1795856018933953124)`
- `08:53:39` — `Policy agntid.tools.demo_status.get_demo_status allowed tool action demo-status.get_demo_status` (`failed_rules=[]`)
- `08:53:40` — Downstream `demo_mcp_server.py` logged `CallToolRequest` (`INFO: 127.0.0.1:55217 - "POST /mcp HTTP/1.1" 200 OK`)
- `08:53:42` — `intent_output_shield (status=passed)` + `task_closed task_id=c4eb6e94-c6cf-446b-b118-64dbe4a5645e` + `Forwarded audit event audit-3306b45b5505 to portal` (`status 201`)

### C. AgntID Console Authoritative Evidence (`https://app.agntid.ai`)
- **`/reporting`:**
  - `Agent`: `refundguard-phase2-probe` | `Tool`: `demo-status / demo-status.get_demo_status` | `Outcome`: `ALLOW (upstream · EXECUTION_SUCCEEDED)` | `Intent coverage`: `Full (contextual)` (`confidence 94%`)
  - `Call flow`: `5 steps, 5 passed, 4273ms total` (`AgntID Intent Parsing`, `AgntID Policy Evaluation`, `AgntID Credential Resolution`, `transport`, `Tool Call`)
- **Runtime `Audit Events`:**
  - `event_id`: `audit-3306b45b5505` | `correlation_id`: `corr-1795856018933953124` | `logical_call_id`: `af5ea392-71f4-4e37-8a7b-967bb24743f8` | `operation_id`: `corr-c243c7a8ffe14422`
  - `Policy`: `agntid.tools.demo_status.get_demo_status` (`policy_id: l03qmrxs4sdl`, `generated_baseline`)
  - `Intent evaluation`: `allow` (`contextual`, `confidence 94%`, `DECISION_CALL_allow`, `model: gpt-6-luna`)
  - `Stage outcomes`: `intent`, `policy`, `credentials`, `transport`, `upstream`, `intent_output_shield` (`breach_detected: false`) all `passed`.

---

## 5. Remaining Caveats / Notes for Phase 3

1. **Auth Mode (`Open auth`):** `achr-runtime` is currently running with `auth_enabled=false`. If multi-actor/OAuth enforcement is needed in Phases 3–4, enable `Require OAuth` and configure `AGNTID_ACCESS_TOKEN` in `.env` (never committed).
2. **Portal Simulator Badge:** The Setup card's `End-to-end protected test` displays `Reverification required` because it tracks the Simulator tab separately from live `/mcp` executions; live `/mcp` protection is verified via `Execution observed`, `/reporting`, and `Audit Events`.
3. **Output Wrapping Behavior:** Note that AgntID's runtime contextual pipeline wrapped/summarized `get_demo_status`'s JSON output into `{"answer": ..., "approved_facts": [...], ...}` before returning it to the client—a useful platform behavior to account for when designing RefundGuard tools in Phase 3.
