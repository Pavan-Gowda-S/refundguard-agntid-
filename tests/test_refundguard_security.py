"""Security and integrity tests for RefundGuard + AgntID integration."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from agntid_integration.bridge import _CONTROL_TOOL_NAMES, _RESERVED_ARG_NAMES, _build_tool_info
from agntid_integration.config import AgntIDConfigError, AgntIDConnectionConfig, load_agntid_config
from experiments.run_experiments import EXPERIMENTS
from refund_guard.agent import create_refundguard_agent
from refund_guard.store import MockRefundStore


def test_refundguard_agent_has_no_direct_store_bypass():
    """LightAgent must never register direct local Python refund tools bypassing AgntID."""
    agent = create_refundguard_agent()
    registered = set(agent.tool_registry.function_mappings.keys())
    for forbidden in (
        "read_order_details",
        "check_refund_eligibility",
        "calculate_refund_amount",
        "execute_refund_payment",
    ):
        assert forbidden not in registered


def test_agntid_config_fails_closed_without_url():
    with pytest.raises(AgntIDConfigError):
        load_agntid_config(env={}, dotenv_path=None)


def test_agntid_config_redacts_secrets_in_summary():
    cfg = AgntIDConnectionConfig(
        server_name="agntid-gateway",
        transport="streamable-http",
        url="http://localhost:8082/mcp",
        auth_header_name="Authorization",
        auth_header_prefix="Bearer",
        api_token="top-secret-token-value",
    )
    rendered = str(cfg.safe_summary())
    assert "top-secret-token-value" not in rendered
    assert "[REDACTED]" in rendered


def test_bridge_strips_internal_agntid_parameters_from_llm_schema():
    fake_tool = SimpleNamespace(
        name="refundguard_execute_refund_payment",
        description="Execute refund",
        inputSchema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "amount": {"type": "number"},
                "agntid_task_id": {"type": "string"},
                "agntid_delegation_id": {"type": "string"},
                "agntid_approval": {"type": "string"},
            },
            "required": ["order_id", "amount", "agntid_task_id"],
        },
    )
    info = _build_tool_info(fake_tool)
    param_names = {p["name"] for p in info["tool_params"]}
    assert param_names == {"order_id", "amount"}
    assert not (param_names & _RESERVED_ARG_NAMES)
    assert "agntid_task_open" in _CONTROL_TOOL_NAMES


def test_mock_store_and_experiments_cover_a_through_g(tmp_path):
    store = MockRefundStore(db_path=tmp_path / "mock_db.json")
    assert store.check_refund_eligibility("#1001")["eligible"] is True
    assert store.check_refund_eligibility("#1003")["eligible"] is False
    tx = store.execute_refund_payment("#1001", 500, "Authorized test")
    assert tx["executed"] is True
    assert len(store.snapshot()["transactions"]) == 1

    exp_ids = [e["id"] for e in EXPERIMENTS]
    assert exp_ids == ["A", "B", "C", "C2", "D", "E", "F", "G", "H"]
