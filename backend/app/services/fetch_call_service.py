import os
import re
from pathlib import Path

EXCLUDED_DIRECTORIES = {
    ".git", "node_modules", "dist", "build", ".venv",
    "venv", "__pycache__", ".pytest_cache", ".next",
    ".vite", "coverage", ".turbo",
}

SOURCE_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}

FETCH_PATTERN = re.compile(
    r"""(?<![\w$.])fetch\s*\(\s*(?P<quote>['"`])(?P<url>.*?)(?P=quote)(?P<options>\s*,\s*\{[\s\S]*?\})?\s*\)""",
    re.DOTALL,
)

METHOD_PATTERN = re.compile(
    r"""\bmethod\s*:\s*(['"])(GET|POST|PUT|PATCH|DELETE|OPTIONS|HEAD)\1""",
    re.IGNORECASE,
)


def _remove_comments(source):
    source = re.sub(r"/\*[\s\S]*?\*/", "", source)
    source = re.sub(r"(?m)^\s*//[^\n]*", "", source)
    return source


def _extract_fetch_calls(source, relative_path):
    calls = []
    cleaned_source = _remove_comments(source)

    for match in FETCH_PATTERN.finditer(cleaned_source):
        url = match.group("url")

        # Skip template literals containing interpolation.
        if "${" in url:
            continue

        options = match.group("options") or ""
        method_match = METHOD_PATTERN.search(options)

        method = (
            method_match.group(2).upper()
            if method_match
            else "GET"
        )

        line_number = cleaned_source.count("\n", 0, match.start()) + 1

        calls.append({
            "method": method,
            "url": url,
            "source_file": relative_path,
            "line_number": line_number,
        })

    return calls


def extract_fetch_calls(repository_path: str | Path) -> dict:
    root = Path(repository_path).resolve()

    if not root.exists() or not root.is_dir():
        raise ValueError("Repository directory does not exist.")

    calls = []
    skipped_files = []

    for current_root, directories, filenames in os.walk(
        root, topdown=True, followlinks=False
    ):
        current_path = Path(current_root)

        directories[:] = [
            name for name in directories
            if name.lower() not in EXCLUDED_DIRECTORIES
            and not (current_path / name).is_symlink()
        ]

        for filename in filenames:
            file_path = current_path / filename

            if file_path.suffix.lower() not in SOURCE_EXTENSIONS:
                continue

            relative_path = file_path.relative_to(root).as_posix()

            if file_path.is_symlink():
                skipped_files.append({
                    "path": relative_path,
                    "reason": "symlink",
                })
                continue

            try:
                source = file_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as error:
                skipped_files.append({
                    "path": relative_path,
                    "reason": "unreadable source file",
                    "detail": str(error),
                })
                continue

            calls.extend(_extract_fetch_calls(source, relative_path))

    calls.sort(
        key=lambda item: (
            item["url"].lower(),
            item["method"],
            item["source_file"].lower(),
            item["line_number"],
        )
    )

    return {
        "repository_path": str(root),
        "fetch_calls_detected": len(calls),
        "fetch_calls": calls,
        "files_skipped": len(skipped_files),
        "skipped_files": skipped_files,
    }
