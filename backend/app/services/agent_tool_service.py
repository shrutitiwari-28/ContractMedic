from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from backend.app.models.agent_models import ToolInvocation, ToolResult
from backend.app.models.agent_state import StepExecutionStatus
from backend.app.services.ai_provider_service import AIProvider, MockAIProvider
from backend.app.services.agent_tool_registry import (
    AgentToolRegistry,
    UnregisteredToolError,
    build_default_tool_registry,
)
from backend.app.services.autonomous_repair_service import (
    execute_approved_repair_workflow,
    propose_repair_workflow,
)
from backend.app.services.contract_intelligence_service import run_contract_intelligence
from backend.app.services.patch_generation_service import generate_code_patch
from backend.app.services.patch_verification_service import verify_patched_repository
from backend.app.services.providers.primary_provider import PrimaryAIProvider
from backend.app.services.repair_recommendation_service import recommend_repair
from backend.app.services.root_cause_service import analyze_root_cause
def _inspect_repo_fallback(repo_root: Path) -> dict:
    files = []
    for p in repo_root.rglob("*"):
        if p.is_file() and not any(part in {".git", ".venv", "venv", "__pycache__", "node_modules"} for part in p.parts):
            files.append(str(p.relative_to(repo_root)))
    return {"file_count": len(files), "files": files[:200]}


def _run_structure_inspection(repo_root: Path) -> dict:
    try:
        from backend.app.services import structure_detector_service as sds
        for fn_name in ("detect_repository_structure", "detect_structure", "analyze_structure", "inspect_structure"):
            fn = getattr(sds, fn_name, None)
            if callable(fn):
                res = fn(repo_root)
                return res if isinstance(res, dict) else {"result": res}
    except Exception:
        pass
    return _inspect_repo_fallback(repo_root)


class AgentToolExecutionService:
    def __init__(
        self,
        registry: Optional[AgentToolRegistry] = None,
        provider: Optional[AIProvider] = None,
        extra_handlers: Optional[Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]]] = None,
    ) -> None:
        self.provider = provider
        self._extra_handlers = extra_handlers or {}
        self.registry = registry or build_default_tool_registry(self._default_handlers())

    def _resolve_provider(self, args: Dict[str, Any]) -> AIProvider:
        if self.provider is not None:
            return self.provider
        if args.get("use_mock_ai"):
            return MockAIProvider()
        return PrimaryAIProvider()

    def _resolve_repo_path(self, args: Dict[str, Any]) -> Path:
        raw = args.get("repo_path")
        return Path(raw).resolve() if raw else Path.cwd().resolve()

    def _handle_inspect_repository(self, args: Dict[str, Any]) -> Dict[str, Any]:
        repo_root = self._resolve_repo_path(args)
        structure = _run_structure_inspection(repo_root)
        return {"repo_path": str(repo_root), "structure": structure}

    def _handle_extract_contracts(self, args: Dict[str, Any]) -> Dict[str, Any]:
        repo_root = self._resolve_repo_path(args)
        contracts = args.get("contracts")
        if not isinstance(contracts, list):
            contracts = []
        return {
            "repo_path": str(repo_root),
            "contracts": contracts,
            "contract_count": len(contracts),
        }

    def _handle_detect_mismatches(self, args: Dict[str, Any]) -> Dict[str, Any]:
        contracts = args.get("contracts")
        if not isinstance(contracts, list):
            contracts = []
        report = run_contract_intelligence(contracts)
        mismatches = report.get("mismatches", []) if isinstance(report, dict) else []
        return {
            "report": report,
            "mismatches": mismatches,
            "mismatch_count": len(mismatches),
        }

    def _handle_analyze_root_causes(self, args: Dict[str, Any]) -> Dict[str, Any]:
        finding = args.get("finding") or {}
        repo_root = self._resolve_repo_path(args)
        provider = self._resolve_provider(args)
        analysis = analyze_root_cause(finding, provider, repo_root=repo_root)
        return {"root_cause": analysis}

    def _handle_propose_repairs(self, args: Dict[str, Any]) -> Dict[str, Any]:
        finding = args.get("finding") or {}
        repo_root = self._resolve_repo_path(args)
        provider = self._resolve_provider(args)
        if args.get("use_workflow"):
            return propose_repair_workflow(repo_root, finding, provider)
        rec = recommend_repair(finding, provider, repo_root=repo_root)
        return {"recommendation": rec}

    def _handle_generate_patch(self, args: Dict[str, Any]) -> Dict[str, Any]:
        finding = args.get("finding") or {}
        repo_root = self._resolve_repo_path(args)
        provider = self._resolve_provider(args)
        patch = generate_code_patch(finding, provider, repo_root=repo_root)
        return {"patch_proposal": patch}

    def _handle_request_approval(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "approval_requested": True,
            "approved": bool(args.get("approved", False)),
            "patch_proposal": args.get("patch_proposal") or {},
        }

    def _handle_apply_approved_patch(self, args: Dict[str, Any]) -> Dict[str, Any]:
        repo_root = self._resolve_repo_path(args)
        finding = args.get("finding") or {}
        patch_proposal = args.get("patch_proposal") or {}
        approved = bool(args.get("approved", False))
        return execute_approved_repair_workflow(
            repo_root=repo_root,
            finding=finding,
            patch_proposal=patch_proposal,
            approved=approved,
            pre_patch_report=args.get("pre_patch_report"),
            regression_test=args.get("regression_test"),
            inspector=args.get("inspector"),
        )

    def _handle_verify_repair(self, args: Dict[str, Any]) -> Dict[str, Any]:
        repo_root = self._resolve_repo_path(args)
        issue_id = str(args.get("issue_id") or "ISSUE-001")
        patch_id = str(args.get("patch_id") or "PATCH-001")
        pre_report = args.get("pre_patch_report") or {"mismatches": []}
        app_record = args.get("application_record") or {}
        inspector = args.get("inspector")
        verification = verify_patched_repository(
            repo_root=repo_root,
            issue_id=issue_id,
            patch_id=patch_id,
            pre_patch_report=pre_report,
            application_record=app_record,
            inspector=inspector,
        )
        return {"verification": verification}

    def _handle_generate_report(self, args: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "report": {
                "session_id": args.get("session_id"),
                "summary": args.get("summary") or "Agent orchestration run completed.",
                "findings_count": args.get("mismatch_count", 0),
            }
        }

    def _default_handlers(self) -> Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]]:
        base: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {
            "inspect_repository": self._handle_inspect_repository,
            "extract_contracts": self._handle_extract_contracts,
            "detect_mismatches": self._handle_detect_mismatches,
            "analyze_root_causes": self._handle_analyze_root_causes,
            "propose_repairs": self._handle_propose_repairs,
            "generate_patch": self._handle_generate_patch,
            "request_approval": self._handle_request_approval,
            "apply_approved_patch": self._handle_apply_approved_patch,
            "verify_repair": self._handle_verify_repair,
            "generate_report": self._handle_generate_report,
        }
        base.update(self._extra_handlers)
        return base

    def execute(self, invocation: ToolInvocation) -> ToolResult:
        start = time.perf_counter()
        try:
            if not isinstance(invocation.arguments, dict):
                return ToolResult(
                    invocation_id=invocation.invocation_id,
                    step_id=invocation.step_id,
                    tool_name=invocation.tool_name,
                    success=False,
                    status=StepExecutionStatus.FAILED,
                    error="Tool arguments must be a dictionary.",
                    duration_ms=(time.perf_counter() - start) * 1000.0,
                )

            tool = self.registry.get_tool(invocation.tool_name)
            handler = tool.handler or self._default_handlers().get(invocation.tool_name)
            if handler is None:
                return ToolResult(
                    invocation_id=invocation.invocation_id,
                    step_id=invocation.step_id,
                    tool_name=invocation.tool_name,
                    success=False,
                    status=StepExecutionStatus.FAILED,
                    error=f"No execution handler bound for tool '{invocation.tool_name}'.",
                    duration_ms=(time.perf_counter() - start) * 1000.0,
                )

            if tool.requires_approval and not invocation.approved and not invocation.arguments.get("approved"):
                return ToolResult(
                    invocation_id=invocation.invocation_id,
                    step_id=invocation.step_id,
                    tool_name=invocation.tool_name,
                    success=False,
                    status=StepExecutionStatus.WAITING_FOR_APPROVAL,
                    output={"approval_required": True, "tool": invocation.tool_name},
                    error=f"Explicit human approval required before executing '{invocation.tool_name}'.",
                    duration_ms=(time.perf_counter() - start) * 1000.0,
                )

            merged_args = dict(invocation.arguments)
            if invocation.approved:
                merged_args["approved"] = True

            output = handler(merged_args)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            if elapsed_ms > tool.timeout_seconds * 1000.0:
                return ToolResult(
                    invocation_id=invocation.invocation_id,
                    step_id=invocation.step_id,
                    tool_name=invocation.tool_name,
                    success=False,
                    status=StepExecutionStatus.TIMED_OUT,
                    output=output if isinstance(output, dict) else {"result": output},
                    error=f"Tool '{invocation.tool_name}' exceeded timeout of {tool.timeout_seconds}s.",
                    duration_ms=elapsed_ms,
                )

            return ToolResult(
                invocation_id=invocation.invocation_id,
                step_id=invocation.step_id,
                tool_name=invocation.tool_name,
                success=True,
                status=StepExecutionStatus.SUCCEEDED,
                output=output if isinstance(output, dict) else {"result": output},
                duration_ms=elapsed_ms,
            )
        except UnregisteredToolError as exc:
            return ToolResult(
                invocation_id=invocation.invocation_id,
                step_id=invocation.step_id,
                tool_name=invocation.tool_name,
                success=False,
                status=StepExecutionStatus.FAILED,
                error=str(exc),
                duration_ms=(time.perf_counter() - start) * 1000.0,
            )
        except Exception as exc:
            return ToolResult(
                invocation_id=invocation.invocation_id,
                step_id=invocation.step_id,
                tool_name=invocation.tool_name,
                success=False,
                status=StepExecutionStatus.FAILED,
                error=f"Tool '{invocation.tool_name}' failed: {exc}",
                duration_ms=(time.perf_counter() - start) * 1000.0,
            )