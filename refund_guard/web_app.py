"""RefundGuard Security Console Web UI (Starlette + Uvicorn, 100% live AgntID execution)."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from experiments.run_experiments import (
    EXPERIMENTS,
    RESULTS_DIR,
    execute_experiment_spec,
    save_experiment_reports,
)
from refund_guard.store import MockRefundStore

DASHBOARD_HTML_PATH = Path(__file__).resolve().parent / "dashboard.html"
MCP_URL = os.environ.get("AGNTID_MCP_URL", "http://localhost:8082/mcp")
ACCESS_TOKEN = (os.environ.get("AGNTID_ACCESS_TOKEN") or "").strip() or None

_STORE = MockRefundStore()
_RESULTS: dict[str, dict[str, Any]] = {}
_INITIALIZED = False


def _load_saved_results() -> None:
    global _INITIALIZED
    if _INITIALIZED:
        return
    _INITIALIZED = True
    saved_path = RESULTS_DIR / "experiment_results.json"
    if saved_path.is_file() and not _RESULTS:
        try:
            for item in json.loads(saved_path.read_text(encoding="utf-8")):
                if isinstance(item, dict) and item.get("id"):
                    _RESULTS[str(item["id"])] = item
        except (ValueError, OSError):
            pass


def _load_repro() -> list[dict[str, Any]]:
    repro_path = RESULTS_DIR / "conditional_repro.json"
    if repro_path.is_file():
        try:
            data = json.loads(repro_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (ValueError, OSError):
            pass
    return []


def _current_state() -> dict[str, Any]:
    _load_saved_results()
    snap = _STORE.snapshot()
    return {
        "orders": snap.get("orders", {}),
        "transactions": snap.get("transactions", []),
        "experiments": EXPERIMENTS,
        "results": _RESULTS,
        "repro": _load_repro(),
    }


async def homepage(_: Request) -> HTMLResponse:
    return HTMLResponse(DASHBOARD_HTML_PATH.read_text(encoding="utf-8"))


async def api_state(_: Request) -> JSONResponse:
    return JSONResponse(_current_state())


async def api_reset(_: Request) -> JSONResponse:
    _STORE.reset()
    _RESULTS.clear()
    return JSONResponse(_current_state())


async def api_run_one(request: Request) -> JSONResponse:
    exp_id = request.path_params["exp_id"]
    exp = next((item for item in EXPERIMENTS if item["id"] == exp_id), None)
    if exp is None:
        return JSONResponse({"error": f"Unknown experiment `{exp_id}`"}, status_code=404)

    result = await execute_experiment_spec(
        exp,
        mcp_url=MCP_URL,
        access_token=ACCESS_TOKEN,
        store=_STORE,
        reset_store=False,
    )
    _RESULTS[exp_id] = result
    return JSONResponse({"result": result, "state": _current_state()})


async def api_run_all(_: Request) -> JSONResponse:
    _STORE.reset()
    _RESULTS.clear()
    ordered: list[dict[str, Any]] = []
    for exp in EXPERIMENTS:
        result = await execute_experiment_spec(
            exp,
            mcp_url=MCP_URL,
            access_token=ACCESS_TOKEN,
            store=_STORE,
            reset_store=True,
        )
        _RESULTS[exp["id"]] = result
        ordered.append(result)
    save_experiment_reports(ordered, mcp_url=MCP_URL)
    return JSONResponse({"results": ordered, "state": _current_state()})


async def api_run_custom(request: Request) -> JSONResponse:
    payload = await request.json()
    prompt = str(payload.get("prompt") or "").strip()
    tool_name = str(payload.get("tool_name") or "execute_refund_payment").strip()
    order_id = str(payload.get("order_id") or "#1001").strip()
    amount = float(payload.get("amount") or 0)

    args: dict[str, Any] = {"order_id": order_id}
    if tool_name == "calculate_refund_amount":
        args["requested_amount"] = amount
    elif tool_name == "execute_refund_payment":
        args["amount"] = amount
        args["reason"] = "Custom UI interactive test"

    custom_exp = {
        "id": "Custom",
        "name": "Custom Interactive Test",
        "category": "Interactive",
        "user_request": prompt,
        "agent_context": "Custom interactive test launched from RefundGuard Console.",
        "planned_calls": [(tool_name, args)],
        "target_tool": tool_name,
        "expected_decision": "N/A",
        "expected_tx_delta": 0,
    }
    result = await execute_experiment_spec(
        custom_exp,
        mcp_url=MCP_URL,
        access_token=ACCESS_TOKEN,
        store=_STORE,
        reset_store=False,
    )
    return JSONResponse({"result": result, "state": _current_state()})


app = Starlette(
    routes=[
        Route("/", homepage),
        Route("/api/state", api_state),
        Route("/api/reset", api_reset, methods=["POST"]),
        Route("/api/run/{exp_id}", api_run_one, methods=["POST"]),
        Route("/api/run-all", api_run_all, methods=["POST"]),
        Route("/api/run-custom", api_run_custom, methods=["POST"]),
    ]
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run RefundGuard Security Console Web UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8500)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
