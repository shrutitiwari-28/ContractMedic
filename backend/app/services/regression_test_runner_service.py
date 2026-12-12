from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


DEFAULT_TEST_TIMEOUT_SECONDS = 20.0
MAX_OUTPUT_CHARS = 4_000

SubprocessRunnerFn = Callable[[List[str], Path, float], subprocess.CompletedProcess]


@dataclass
class TestRunResult:
    issue_id: str
    status: str  # "PASSED" | "FAILED" | "TIMEOUT" | "ERROR"
    passed: bool
    exit_code: Optional[int] = None
    passed_count: int = 0
    failed_count: int = 0
    duration_seconds: float = 0.0
    stdout: str = ""
    stderr: str = ""
    command: List[str] = field(default_factory=list)
    error_message: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "status": self.status,
            "passed": self.passed,
            "exit_code": self.exit_code,
            "passed_count": self.passed_count,
            "failed_count": self.failed_count,
            "duration_seconds": self.duration_seconds,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "command": self.command,
            "error_message": self.error_message,
            "metadata": self.metadata,
        }


def _default_subprocess_runner(
    cmd: List[str],
    cwd: Path,
    timeout_seconds: float,
) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )


def _trim(text: Optional[str]) -> str:
    if not text:
        return ""
    clean = text.strip()
    if len(clean) <= MAX_OUTPUT_CHARS:
        return clean
    return clean[:MAX_OUTPUT_CHARS] + "\n... [TRUNCATED]"


def _parse_pytest_counts(output: str) -> tuple[int, int]:
    passed_m = re.search(r"(\d+)\s+passed", output)
    failed_m = re.search(r"(\d+)\s+failed", output)
    p_cnt = int(passed_m.group(1)) if passed_m else 0
    f_cnt = int(failed_m.group(1)) if failed_m else 0
    return p_cnt, f_cnt


def _is_safe_rel_path(rel_path: str) -> bool:
    clean = rel_path.replace("\\", "/").lstrip("/").strip()
    if not clean or ":" in clean or "\x00" in clean:
        return False
    parts = [p for p in clean.split("/") if p]
    return bool(parts) and ".." not in parts and "." not in parts


def run_regression_test(
    repo_root: Path,
    test_spec: Dict[str, Any],
    timeout_seconds: float = DEFAULT_TEST_TIMEOUT_SECONDS,
    runner: Optional[SubprocessRunnerFn] = None,
) -> Dict[str, Any]:
    import time

    exec_runner = runner or _default_subprocess_runner
    issue_id = str(test_spec.get("issue_id") or "ISSUE-001")
    test_code = test_spec.get("test_code")
    raw_test_file = str(test_spec.get("test_file") or "tests/test_contract_regression.py").strip()
    framework = str(test_spec.get("framework") or "pytest").strip().lower()

    if framework != "pytest":
        return TestRunResult(
            issue_id=issue_id,
            status="ERROR",
            passed=False,
            error_message=f"Test runner currently supports pytest; received '{framework}'.",
        ).to_dict()

    if not _is_safe_rel_path(raw_test_file):
        return TestRunResult(
            issue_id=issue_id,
            status="ERROR",
            passed=False,
            error_message="Unsafe or invalid test_file path.",
        ).to_dict()

    start = time.perf_counter()

    if isinstance(test_code, str) and test_code.strip():
        # Execute generated test inside an isolated temporary directory inside/alongside repo context
        with tempfile.TemporaryDirectory(prefix="cm_regtest_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            file_name = Path(raw_test_file).name
            if not file_name.startswith("test_"):
                file_name = f"test_{file_name}"
            if not file_name.endswith(".py"):
                file_name = f"{file_name}.py"

            target_test_path = tmp_path / file_name
            target_test_path.write_text(test_code.strip() + "\n", encoding="utf-8")
            cmd = [sys.executable, "-m", "pytest", "-q", str(target_test_path)]

            try:
                proc = exec_runner(cmd, repo_root, timeout_seconds)
            except subprocess.TimeoutExpired:
                elapsed = round(time.perf_counter() - start, 3)
                return TestRunResult(
                    issue_id=issue_id,
                    status="TIMEOUT",
                    passed=False,
                    duration_seconds=elapsed,
                    command=cmd,
                    error_message=f"Regression test timed out after {timeout_seconds}s.",
                ).to_dict()
            except Exception as exc:
                elapsed = round(time.perf_counter() - start, 3)
                return TestRunResult(
                    issue_id=issue_id,
                    status="ERROR",
                    passed=False,
                    duration_seconds=elapsed,
                    command=cmd,
                    error_message=f"Failed to execute regression test: {exc}",
                ).to_dict()

            elapsed = round(time.perf_counter() - start, 3)
            out_str = _trim(proc.stdout)
            err_str = _trim(proc.stderr)
            p_cnt, f_cnt = _parse_pytest_counts(out_str + "\n" + err_str)
            passed = proc.returncode == 0
            if passed and p_cnt == 0:
                p_cnt = 1

            return TestRunResult(
                issue_id=issue_id,
                status="PASSED" if passed else "FAILED",
                passed=passed,
                exit_code=proc.returncode,
                passed_count=p_cnt,
                failed_count=f_cnt,
                duration_seconds=elapsed,
                stdout=out_str,
                stderr=err_str,
                command=cmd,
                metadata={"isolated_test_file": file_name},
            ).to_dict()

    # Otherwise execute an existing test file inside repo_root
    resolved_file = (repo_root.resolve() / raw_test_file.replace("\\", "/").lstrip("/")).resolve()
    try:
        resolved_file.relative_to(repo_root.resolve())
    except ValueError:
        return TestRunResult(
            issue_id=issue_id,
            status="ERROR",
            passed=False,
            error_message="test_file escapes repository root.",
        ).to_dict()

    if not resolved_file.exists() or not resolved_file.is_file():
        return TestRunResult(
            issue_id=issue_id,
            status="ERROR",
            passed=False,
            error_message=f"Test file '{raw_test_file}' not found.",
        ).to_dict()

    cmd = [sys.executable, "-m", "pytest", "-q", str(resolved_file)]
    try:
        proc = exec_runner(cmd, repo_root, timeout_seconds)
    except subprocess.TimeoutExpired:
        elapsed = round(time.perf_counter() - start, 3)
        return TestRunResult(
            issue_id=issue_id,
            status="TIMEOUT",
            passed=False,
            duration_seconds=elapsed,
            command=cmd,
            error_message=f"Regression test timed out after {timeout_seconds}s.",
        ).to_dict()
    except Exception as exc:
        elapsed = round(time.perf_counter() - start, 3)
        return TestRunResult(
            issue_id=issue_id,
            status="ERROR",
            passed=False,
            duration_seconds=elapsed,
            command=cmd,
            error_message=f"Failed to execute regression test: {exc}",
        ).to_dict()

    elapsed = round(time.perf_counter() - start, 3)
    out_str = _trim(proc.stdout)
    err_str = _trim(proc.stderr)
    p_cnt, f_cnt = _parse_pytest_counts(out_str + "\n" + err_str)
    passed = proc.returncode == 0
    if passed and p_cnt == 0:
        p_cnt = 1

    return TestRunResult(
        issue_id=issue_id,
        status="PASSED" if passed else "FAILED",
        passed=passed,
        exit_code=proc.returncode,
        passed_count=p_cnt,
        failed_count=f_cnt,
        duration_seconds=elapsed,
        stdout=out_str,
        stderr=err_str,
        command=cmd,
        metadata={"repo_test_file": raw_test_file},
    ).to_dict()