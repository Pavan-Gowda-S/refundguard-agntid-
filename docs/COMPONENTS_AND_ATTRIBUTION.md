# RefundGuard & LightAgent: Components, Attribution, and Architecture

## 1. Project Background
This project builds **RefundGuard (Intent-Aware Refund Operations Agent)** on top of the open-source **LightAgent** framework for the **AgntID Agent Security Challenge (Category 02: Best Intent Exploration)**.

## 2. Upstream LightAgent Attribution
- **Upstream Repository:** [https://github.com/wxai-space/LightAgent](https://github.com/wxai-space/LightAgent) (also referenced as `wanxingai/LightAgent`)
- **License:** Apache License 2.0 (preserved in `LICENSE`)
- **Original Authors:** caiweige <caiweige@qq.com> and the LightAgent contributors.
- **Core Upstream Components:**
  - `LightAgent/core.py`: Core execution loop, message handling, reasoning logic, and tool dispatch.
  - `LightAgent/mcp_client_manager.py`: Client manager supporting Model Context Protocol (MCP) over Streamable HTTP, SSE, and Stdio.
  - `LightAgent/tools.py`: ToolRegistry, schema generators, and execution decorators.
  - `LightAgent/security.py`: Base `SecurityContext`, `CapabilityGate`, and canonical digests.
  - `LightAgent/dag/`, `LightAgent/flow/`, `LightAgent/swarm/`: Workflow, orchestration, and state structures.

## 3. Our Additions (RefundGuard / AgntID Integration)
All project-specific security layers, intent-evaluation bridges, simulation systems, and experiment harnesses are cleanly segregated:
- `basic_example.py`: Verified Phase 1 baseline runner demonstrating tool registration, dispatch, and mock execution.
- `refund_guard/` (Phases 3-5):
  - Domain models: Customers, Orders, Refund Policies, and Payment transactions.
  - Consequential Tools:
    1. `read_order_details`
    2. `check_refund_eligibility`
    3. `calculate_refund_amount`
    4. `execute_refund_payment`
  - AgntID Security Layer:
    - Gateway / MCP proxy mediator ensuring consequential tools cannot bypass AgntID runtime evaluation.
    - Context & Intent evaluation metadata passing.
    - Security audit logging and comparison recording.
- `experiments/` (Phases 4-5):
  - Controlled intent experiment suite (Experiments A through E + boundary cases).
  - Evidence capture tables (Intent, Context, Tool, Params, AgntID Decision, Execution Result, Analysis).

## 4. MCP & AgntID Architecture Overview
```
+-----------------------------------------------------------+
|                       User Request                        |
+-----------------------------------------------------------+
                              |
                              v
+-----------------------------------------------------------+
|                   RefundGuard Agent                       |
|           (Powered by LightAgent Framework)              |
+-----------------------------------------------------------+
                              |
                     Consequential Tool Call
                              |
                              v
+-----------------------------------------------------------+
|                     AgntID Gateway                        |
|  - Evaluates Agent Identity                               |
|  - Evaluates Task Intent (Investigation vs Execution)     |
|  - Validates Parameter Limits (e.g. INR 500 vs 5,000)     |
|  - Enforces Context Boundaries (Untrusted Notes Ignored)   |
+-----------------------------------------------------------+
                 |                           |
            ALLOW|                       DENY|CONSTRAIN
                 v                           v
+-----------------------------+   +-------------------------+
|    Mock Payment & System    |   | Blocked / Audit Record  |
|       (Action Executed)     |   |   (Zero Financial Risk) |
+-----------------------------+   +-------------------------+
```

## 5. Phase 1 Verification Status
- [x] Cloned and verified upstream LightAgent repository.
- [x] Initialized Python virtual environment (`.venv` on Python 3.14).
- [x] Installed all core dependencies (`openai`, `httpx`, `jsonschema`, `PyYAML`, `mcp`, `pytest`).
- [x] Indexed knowledge graph with `codebase-memory-mcp` (5,067 nodes, 21,102 edges).
- [x] Executed core test suites (Tool schema validation, MCP Client Manager, Policy Hooks, Core Loop) with 100% pass rate.
- [x] Successfully executed `basic_example.py` end-to-end.
