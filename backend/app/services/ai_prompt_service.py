from __future__ import annotations

import json
from typing import Any, Dict, List, Optional


PROMPT_VERSION = "1.0.0"
SUPPORTED_MODES = ("root_cause", "repair_recommendation", "code_patch", "regression_test")


def _format_evidence_block(finding: Dict[str, Any], evidence: Optional[Dict[str, Any]]) -> str:
    ev = evidence or {}
    fe = ev.get("frontend") or {}
    be = ev.get("backend") or {}

    lines: List[str] = [
        f"Issue ID: {finding.get('issue_id') or finding.get('id') or 'ISSUE-001'}",
        f"Issue Type: {finding.get('issue', 'UNKNOWN')}",
        f"Severity: {finding.get('severity', 'MEDIUM')}",
        f"Confidence: {finding.get('confidence', 0.0)}",
        f"HTTP Method: {finding.get('method', 'GET')}",
        f"Endpoint: {finding.get('endpoint', '/')}",
        f"Field / Param: {finding.get('field') or finding.get('field_name') or 'N/A'}",
        f"Backend Type: {finding.get('backend_type') or 'N/A'}",
        f"Frontend Type: {finding.get('frontend_type') or 'N/A'}",
        f"Deterministic Evidence: {json.dumps(finding.get('evidence') or {}, ensure_ascii=True)}",
    ]

    if fe:
        lines.append(
            f"Frontend Snippet ({fe.get('file', 'unknown')}:{fe.get('line', '?')}):\n"
            f"```ts\n{str(fe.get('code', ''))[:1500]}\n```"
        )
    if be:
        lines.append(
            f"Backend Snippet ({be.get('file', 'unknown')}:{be.get('line', '?')}):\n"
            f"```python\n{str(be.get('code', ''))[:1500]}\n```"
        )

    return "\n".join(lines)


def build_root_cause_prompt(finding: Dict[str, Any], evidence: Optional[Dict[str, Any]] = None) -> str:
    ctx = _format_evidence_block(finding, evidence)
    return (
        f"You are ContractMedic's API integration root-cause analyzer (prompt v{PROMPT_VERSION}).\n"
        "Analyze ONLY the provided finding and source snippets. Do not invent files or lines.\n"
        "Return ONLY valid JSON matching this schema:\n"
        '{"issue_id": "string", "root_cause": "string", "affected_files": ["string"], '
        '"explanation": "string", "confidence": 0.0}\n\n'
        f"{ctx}\n"
    )


def build_repair_recommendation_prompt(finding: Dict[str, Any], evidence: Optional[Dict[str, Any]] = None) -> str:
    ctx = _format_evidence_block(finding, evidence)
    return (
        f"You are ContractMedic's repair strategist (prompt v{PROMPT_VERSION}).\n"
        "Decide whether frontend, backend, or both should change based on evidence and intended API behavior.\n"
        "Never assume the frontend is always wrong.\n"
        "Return ONLY valid JSON matching this schema:\n"
        '{"issue_id": "string", "recommended_action": "string", "target_side": "frontend|backend|both", '
        '"target_file": "string", "reason": "string", "risk": "low|medium|high", "tests_to_run": ["string"], '
        '"requires_approval": true}\n\n'
        f"{ctx}\n"
    )


def build_code_patch_prompt(finding: Dict[str, Any], evidence: Optional[Dict[str, Any]] = None) -> str:
    ctx = _format_evidence_block(finding, evidence)
    return (
        f"You are ContractMedic's patch generator (prompt v{PROMPT_VERSION}).\n"
        "Produce a minimal, exact code replacement tied strictly to the provided snippet.\n"
        "Return ONLY valid JSON matching this schema:\n"
        '{"issue_id": "string", "target_file": "string", "original_snippet": "string", '
        '"replacement_snippet": "string", "unified_diff": "string", "reason": "string"}\n\n'
        f"{ctx}\n"
    )


def build_regression_test_prompt(finding: Dict[str, Any], evidence: Optional[Dict[str, Any]] = None) -> str:
    ctx = _format_evidence_block(finding, evidence)
    return (
        f"You are ContractMedic's regression test author (prompt v{PROMPT_VERSION}).\n"
        "Write a focused test that catches this exact mismatch before repair and passes after repair.\n"
        "Return ONLY valid JSON matching this schema:\n"
        '{"issue_id": "string", "test_file": "string", "framework": "pytest|vitest|jest", '
        '"test_name": "string", "test_code": "string", "verifies": "string"}\n\n'
        f"{ctx}\n"
    )


def build_prompt(mode: str, finding: Dict[str, Any], evidence: Optional[Dict[str, Any]] = None) -> str:
    builders = {
        "root_cause": build_root_cause_prompt,
        "repair_recommendation": build_repair_recommendation_prompt,
        "code_patch": build_code_patch_prompt,
        "regression_test": build_regression_test_prompt,
    }
    if mode not in builders:
        raise ValueError(f"Unsupported prompt mode '{mode}'. Expected one of {SUPPORTED_MODES}.")
    return builders[mode](finding, evidence)