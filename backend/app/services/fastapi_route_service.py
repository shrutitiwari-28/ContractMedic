import ast
import os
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
    "trace": ["TRACE"],
}


def _string_value(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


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


def _get_call_name(node):
    if isinstance(node, ast.Name):
        return node.id

    if isinstance(node, ast.Attribute):
        return node.attr

    return None


def _extract_methods(decorator):
    if not isinstance(decorator, ast.Call):
        return None

    call_name = _get_call_name(decorator.func)

    if call_name in HTTP_METHODS:
        return HTTP_METHODS[call_name]

    if call_name == "api_route":
        for keyword in decorator.keywords:
            if keyword.arg == "methods" and isinstance(keyword.value, (ast.List, ast.Tuple)):
                methods = [
                    item.value.upper()
                    for item in keyword.value.elts
                    if isinstance(item, ast.Constant)
                    and isinstance(item.value, str)
                ]
                return sorted(set(methods))

        return ["GET"]

    return None


def extract_fastapi_routes(repository_path: str | Path) -> dict:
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
            if not filename.endswith(".py"):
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
                tree = ast.parse(source, filename=relative_path)
            except (OSError, UnicodeDecodeError, SyntaxError) as error:
                skipped_files.append({
                    "path": relative_path,
                    "reason": "unreadable or invalid Python file",
                    "detail": str(error),
                })
                continue

            router_prefixes = {}
            included_prefixes = {}

            for node in ast.walk(tree):
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    value = node.value
                    if not isinstance(value, ast.Call):
                        continue

                    if _get_call_name(value.func) != "APIRouter":
                        continue

                    targets = (
                        node.targets if isinstance(node, ast.Assign)
                        else [node.target]
                    )

                    prefix = ""

                    for keyword in value.keywords:
                        if keyword.arg == "prefix":
                            prefix = _string_value(keyword.value) or ""

                    for target in targets:
                        if isinstance(target, ast.Name):
                            router_prefixes[target.id] = prefix

                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr != "include_router":
                        continue

                    if not node.args or not isinstance(node.args[0], ast.Name):
                        continue

                    router_name = node.args[0].id
                    prefix = ""

                    for keyword in node.keywords:
                        if keyword.arg == "prefix":
                            prefix = _string_value(keyword.value) or ""

                    included_prefixes.setdefault(router_name, []).append(prefix)

            for node in ast.walk(tree):
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue

                for decorator in node.decorator_list:
                    methods = _extract_methods(decorator)

                    if not methods:
                        continue

                    call = decorator
                    if not isinstance(call, ast.Call):
                        continue

                    path = (
                        _string_value(call.args[0])
                        if call.args else None
                    )

                    if path is None:
                        continue

                    if not isinstance(call.func, ast.Attribute):
                        continue

                    base = call.func.value
                    base_name = base.id if isinstance(base, ast.Name) else None

                    if not base_name:
                        continue

                    router_prefix = router_prefixes.get(base_name, "")
                    mount_prefixes = included_prefixes.get(base_name)

                    if mount_prefixes:
                        prefixes = mount_prefixes
                    else:
                        prefixes = [""]

                    for mount_prefix in prefixes:
                        full_path = _combine_paths(
                            mount_prefix,
                            router_prefix,
                            path,
                        )

                        for method in methods:
                            routes.append({
                                "method": method,
                                "path": full_path,
                                "function_name": node.name,
                                "source_file": relative_path,
                                "line_number": node.lineno,
                            })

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
