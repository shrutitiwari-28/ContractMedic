import json
import os
from pathlib import Path

EXCLUDED_DIRECTORIES = {
    ".git", "node_modules", "dist", "build", ".venv",
    "venv", "__pycache__", ".next", ".vite", "coverage",
}

FRONTEND_PACKAGES = {
    "react": "React",
    "vue": "Vue",
    "@angular/core": "Angular",
    "next": "Next.js",
    "svelte": "Svelte",
    "nuxt": "Nuxt",
}

BACKEND_PACKAGES = {
    "express": "Express",
    "fastify": "Fastify",
    "koa": "Koa",
    "hono": "Hono",
}

PYTHON_BACKENDS = {
    "fastapi": "FastAPI",
    "django": "Django",
    "flask": "Flask",
}

def detect_repository_structure(repository_path: str | Path) -> dict:
    root = Path(repository_path).resolve()

    if not root.exists() or not root.is_dir():
        raise ValueError("Repository directory does not exist.")

    frontend = set()
    backend = set()
    evidence = []

    for current_root, directories, filenames in os.walk(
        root, topdown=True, followlinks=False
    ):
        current_path = Path(current_root)
        directories[:] = [
            name for name in directories
            if name.lower() not in EXCLUDED_DIRECTORIES
            and not (current_path / name).is_symlink()
        ]

        files = set(filenames)

        if "package.json" in files:
            package_file = current_path / "package.json"
            try:
                package_data = json.loads(package_file.read_text(encoding="utf-8"))
                dependencies = {}
                for section in ("dependencies", "devDependencies"):
                    dependencies.update(package_data.get(section, {}))

                for package, framework in FRONTEND_PACKAGES.items():
                    if package in dependencies:
                        frontend.add(framework)
                        evidence.append({
                            "path": package_file.relative_to(root).as_posix(),
                            "technology": framework,
                        })

                for package, framework in BACKEND_PACKAGES.items():
                    if package in dependencies:
                        backend.add(framework)
                        evidence.append({
                            "path": package_file.relative_to(root).as_posix(),
                            "technology": framework,
                        })
            except (OSError, json.JSONDecodeError, TypeError):
                evidence.append({
                    "path": package_file.relative_to(root).as_posix(),
                    "technology": "package.json",
                    "note": "Could not parse package file",
                })

        for dependency_file in ("requirements.txt", "pyproject.toml", "Pipfile"):
            if dependency_file not in files:
                continue

            path = current_path / dependency_file
            try:
                content = path.read_text(encoding="utf-8").lower()
                for package, framework in PYTHON_BACKENDS.items():
                    if package in content:
                        backend.add(framework)
                        evidence.append({
                            "path": path.relative_to(root).as_posix(),
                            "technology": framework,
                        })
            except OSError:
                continue

        if "manage.py" in files:
            backend.add("Django")
            evidence.append({
                "path": (current_path / "manage.py").relative_to(root).as_posix(),
                "technology": "Django",
            })

    frontend_detected = bool(frontend)
    backend_detected = bool(backend)

    if frontend_detected and backend_detected:
        project_type = "full_stack"
    elif frontend_detected:
        project_type = "frontend"
    elif backend_detected:
        project_type = "backend"
    else:
        project_type = "unknown"

    return {
        "repository_path": str(root),
        "project_type": project_type,
        "frontend_detected": frontend_detected,
        "backend_detected": backend_detected,
        "frontend_frameworks": sorted(frontend),
        "backend_frameworks": sorted(backend),
        "evidence": evidence,
    }
