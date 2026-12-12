import os
import re
from pathlib import Path

EXCLUDED_DIRECTORIES = {
    ".git", "node_modules", "dist", "build", ".venv",
    "venv", "__pycache__", ".pytest_cache", ".next",
    ".vite", "coverage", ".turbo",
}

HTTP_METHODS = {
    "get": ["GET"],
    "post": ["POST"],
    "put": ["PUT"],
    "delete": ["DELETE"],
    "patch": ["PATCH"],
    "options": ["OPTIONS"],
    "head": ["HEAD"],
    "all": ["ALL"],
}


def _combine_paths(*parts):
    result = ""

    for part in parts:
        if not part:
            continue

        if not result:
            result = "/" + part.strip("/")
        else:
            result = result.rstrip("/") + "/" + part.strip("/")

    if not result:
        return "/"

    if parts and parts[-1] == "/":
        return result.rstrip("/") + "/"

    return result


def _remove_comments(source):
    pattern = r"""(?m)//[^\n]*|/\*[\s\S]*?\*/"""
    return re.sub(pattern, lambda match: "\n" * match.group(0).count("\n"), source)


def _find_routes(source, relative_path):
    routes = []

    router_names = set(
        re.findall(
            r"\b(?:const|let|var)\s+(\w+)\s*=\s*(?:express\s*\.\s*)?Router\s*\(",
            source,
        )
    )

    router_names.update(
        re.findall(
            r"\b(?:const|let|var)\s+(\w+)\s*=\s*express\s*\.\s*Router\s*\(",
            source,
        )
    )

    mount_prefixes = {}

    mount_pattern = re.compile(
        r"""(?P<receiver>\w+)\s*\.\s*use\s*\(\s*(['"])(?P<prefix>.*?)\2\s*,\s*(?P<router>\w+)\s*\)""",
        re.DOTALL,
    )

    for match in mount_pattern.finditer(source):
        router_name = match.group("router")
        if router_name in router_names:
            mount_prefixes.setdefault(router_name, []).append(
                match.group("prefix")
            )

    route_pattern = re.compile(
        r"""(?P<receiver>\w+)\s*\.\s*(?P<method>get|post|put|delete|patch|options|head|all)\s*\(\s*(['"])(?P<path>.*?)\3""",
        re.DOTALL | re.IGNORECASE,
    )

    for match in route_pattern.finditer(source):
        receiver = match.group("receiver")
        method = match.group("method").lower()
        path = match.group("path")

        if receiver in router_names:
            prefixes = mount_prefixes.get(receiver, [""])
        else:
            prefixes = [""]

        line_number = source.count("\n", 0, match.start()) + 1

        for prefix in prefixes:
            routes.append({
                "method": HTTP_METHODS[method][0],
                "path": _combine_paths(prefix, path),
                "function_name": None,
                "source_file": relative_path,
                "line_number": line_number,
            })

    return routes


def extract_express_routes(repository_path: str | Path) -> dict:
    root = Path(repository_path).resolve()

    if not root.exists() or not root.is_dir():
        raise ValueError("Repository directory does not exist.")

    routes = []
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
            if Path(filename).suffix.lower() not in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}:
                continue

            file_path = current_path / filename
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

            cleaned_source = _remove_comments(source)
            routes.extend(_find_routes(cleaned_source, relative_path))

    routes.sort(
        key=lambda item: (
            item["path"].lower(),
            item["method"],
            item["source_file"].lower(),
            item["line_number"],
        )
    )

    return {
        "repository_path": str(root),
        "routes_detected": len(routes),
        "routes": routes,
        "files_skipped": len(skipped_files),
        "skipped_files": skipped_files,
    }
