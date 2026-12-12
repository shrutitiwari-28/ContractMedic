from __future__ import annotations

import pytest

from backend.app.services.agent_tool_registry import (
    AgentToolRegistry,
    RegisteredTool,
    UnregisteredToolError,
    build_default_tool_registry,
)


def test_default_registry_contains_expected_tools_and_metadata() -> None:
    registry = build_default_tool_registry()
    expected = {
        "inspect_repository",
        "extract_contracts",
        "detect_mismatches",
        "analyze_root_causes",
        "propose_repairs",
        "generate_patch",
        "request_approval",
        "apply_approved_patch",
        "verify_repair",
        "generate_report",
    }
    assert expected.issubset(set(registry.names()))
    mismatch_tool = registry.get_tool("detect_mismatches")
    assert mismatch_tool.requires_approval is False
    assert mismatch_tool.timeout_seconds == 30.0

    apply_tool = registry.get_tool("apply_approved_patch")
    assert apply_tool.requires_approval is True


def test_unregistered_tool_raises_error() -> None:
    registry = AgentToolRegistry()
    assert registry.has_tool("nonexistent_tool") is False
    with pytest.raises(UnregisteredToolError):
        registry.get_tool("nonexistent_tool")


def test_custom_tool_registration_and_handler_binding() -> None:
    registry = AgentToolRegistry()
    registry.register(
        RegisteredTool(
            name="custom_probe",
            description="Custom read-only probe",
            input_schema={"type": "object"},
            output_schema={"type": "object"},
            timeout_seconds=10.0,
            permission_level="read",
            requires_approval=False,
            handler=lambda args: {"echo": args.get("x", 0)},
        )
    )
    tool = registry.get_tool("custom_probe")
    assert tool.handler is not None
    assert tool.handler({"x": 7}) == {"echo": 7}