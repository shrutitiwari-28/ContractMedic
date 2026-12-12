from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


ToolHandler = Callable[[Dict[str, Any]], Dict[str, Any]]


class UnregisteredToolError(KeyError):
    def __init__(self, tool_name: str) -> None:
        self.tool_name = tool_name
        super().__init__(f"Tool '{tool_name}' is not registered in the agent tool registry.")


@dataclass
class RegisteredTool:
    name: str
    description: str
    input_schema: Dict[str, Any] = field(default_factory=dict)
    output_schema: Dict[str, Any] = field(default_factory=dict)
    timeout_seconds: float = 30.0
    permission_level: str = "read"
    requires_approval: bool = False
    handler: Optional[ToolHandler] = None

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "timeout_seconds": self.timeout_seconds,
            "permission_level": self.permission_level,
            "requires_approval": self.requires_approval,
        }


class AgentToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, RegisteredTool] = {}

    def register(self, tool: RegisteredTool, overwrite: bool = False) -> RegisteredTool:
        if not tool.name or not tool.name.strip():
            raise ValueError("Tool name must be non-empty.")
        if tool.name in self._tools and not overwrite:
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool
        return tool

    def has_tool(self, name: str) -> bool:
        return name in self._tools

    def get_tool(self, name: str) -> RegisteredTool:
        if name not in self._tools:
            raise UnregisteredToolError(name)
        return self._tools[name]

    def list_tools(self) -> List[Dict[str, Any]]:
        return [self._tools[k].to_metadata() for k in sorted(self._tools.keys())]

    def names(self) -> List[str]:
        return sorted(self._tools.keys())


def build_default_tool_registry(handlers: Optional[Dict[str, ToolHandler]] = None) -> AgentToolRegistry:
    fn_map = handlers or {}
    specs: List[RegisteredTool] = [
        RegisteredTool(
            name="inspect_repository",
            description="Inspect repository structure and source files",
            input_schema={"type": "object", "properties": {"repo_path": {"type": "string"}}},
            output_schema={"type": "object", "properties": {"files": {"type": "array"}}},
            timeout_seconds=30.0,
            permission_level="read",
            requires_approval=False,
            handler=fn_map.get("inspect_repository"),
        ),
        RegisteredTool(
            name="extract_contracts",
            description="Extract frontend and backend API contracts",
            input_schema={"type": "object", "properties": {"repo_path": {"type": "string"}}},
            output_schema={"type": "object", "properties": {"contracts": {"type": "array"}}},
            timeout_seconds=45.0,
            permission_level="read",
            requires_approval=False,
            handler=fn_map.get("extract_contracts"),
        ),
        RegisteredTool(
            name="detect_mismatches",
            description="Run deterministic contract mismatch detection",
            input_schema={"type": "object", "properties": {"contracts": {"type": "array"}}},
            output_schema={"type": "object", "properties": {"mismatches": {"type": "array"}}},
            timeout_seconds=30.0,
            permission_level="read",
            requires_approval=False,
            handler=fn_map.get("detect_mismatches"),
        ),
        RegisteredTool(
            name="analyze_root_causes",
            description="Run AI root-cause analysis on detected mismatches",
            input_schema={"type": "object", "properties": {"finding": {"type": "object"}}},
            output_schema={"type": "object", "properties": {"root_cause": {"type": "string"}}},
            timeout_seconds=60.0,
            permission_level="read",
            requires_approval=False,
            handler=fn_map.get("analyze_root_causes"),
        ),
        RegisteredTool(
            name="propose_repairs",
            description="Generate repair recommendations and proposals",
            input_schema={"type": "object", "properties": {"finding": {"type": "object"}}},
            output_schema={"type": "object", "properties": {"recommendation": {"type": "object"}}},
            timeout_seconds=60.0,
            permission_level="read",
            requires_approval=False,
            handler=fn_map.get("propose_repairs"),
        ),
        RegisteredTool(
            name="generate_patch",
            description="Generate code patch proposal and regression test",
            input_schema={"type": "object", "properties": {"finding": {"type": "object"}}},
            output_schema={"type": "object", "properties": {"patch_proposal": {"type": "object"}}},
            timeout_seconds=60.0,
            permission_level="write",
            requires_approval=False,
            handler=fn_map.get("generate_patch"),
        ),
        RegisteredTool(
            name="request_approval",
            description="Create explicit human approval checkpoint before applying patch",
            input_schema={"type": "object", "properties": {"patch_proposal": {"type": "object"}}},
            output_schema={"type": "object", "properties": {"approved": {"type": "boolean"}}},
            timeout_seconds=30.0,
            permission_level="approval",
            requires_approval=True,
            handler=fn_map.get("request_approval"),
        ),
        RegisteredTool(
            name="apply_approved_patch",
            description="Apply approved patch to target source file",
            input_schema={"type": "object", "properties": {"approved": {"type": "boolean"}}},
            output_schema={"type": "object", "properties": {"application": {"type": "object"}}},
            timeout_seconds=45.0,
            permission_level="write",
            requires_approval=True,
            handler=fn_map.get("apply_approved_patch"),
        ),
        RegisteredTool(
            name="verify_repair",
            description="Verify patched repository, run regression tests, and compare state",
            input_schema={"type": "object", "properties": {"issue_id": {"type": "string"}}},
            output_schema={"type": "object", "properties": {"verification": {"type": "object"}}},
            timeout_seconds=60.0,
            permission_level="write",
            requires_approval=False,
            handler=fn_map.get("verify_repair"),
        ),
        RegisteredTool(
            name="generate_report",
            description="Compile final execution and verification report",
            input_schema={"type": "object", "properties": {"session_id": {"type": "string"}}},
            output_schema={"type": "object", "properties": {"report": {"type": "object"}}},
            timeout_seconds=30.0,
            permission_level="report",
            requires_approval=False,
            handler=fn_map.get("generate_report"),
        ),
    ]

    registry = AgentToolRegistry()
    for spec in specs:
        registry.register(spec)
    return registry