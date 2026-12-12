import os
from pathlib import Path

EXCLUDED_DIRECTORIES = {
    ".git", "node_modules", "dist", "build", ".venv",
    "venv", "__pycache__", ".pytest_cache", ".next",
    ".vite", "coverage", ".turbo",
}

LANGUAGE_EXTENSIONS = {
    ".py": "Python",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".java": "Java",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".cc": "C++",
    ".cxx": "C++",
    ".hpp": "C++",
    ".cs": "C#",
    ".go": "Go",
    ".rs": "Rust",
    ".rb": "Ruby",
    ".php": "PHP",
    ".swift": "Swift",
    ".kt": "Kotlin",
    ".kts": "Kotlin",
    ".dart": "Dart",
    ".scala": "Scala",
    ".sh": "Shell",
    ".bash": "Shell",
    ".ps1": "PowerShell",
    ".sql": "SQL",
    ".r": "R",
    ".lua": "Lua",
    ".pl": "Perl",
    ".ex": "Elixir",
    ".exs": "Elixir",
    ".erl": "Erlang",
    ".hrl": "Erlang",
    ".vue": "Vue",
    ".svelte": "Svelte",
}

def detect_repository_languages(repository_path: str | Path) -> dict:
    root = Path(repository_path).resolve()

    if not root.exists() or not root.is_dir():
        raise ValueError("Repository directory does not exist.")

    language_counts = {}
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
            relative_path = file_path.relative_to(root).as_posix()

            if file_path.is_symlink():
                skipped_files.append({
                    "path": relative_path,
                    "reason": "symlink",
                })
                continue

            extension = file_path.suffix.lower()
            language = LANGUAGE_EXTENSIONS.get(extension)

            if not language:
                continue

            try:
                if not file_path.is_file():
                    continue

                language_counts[language] = language_counts.get(language, 0) + 1

            except OSError:
                skipped_files.append({
                    "path": relative_path,
                    "reason": "unreadable file",
                })

    languages = [
        {
            "language": language,
            "file_count": count,
        }
        for language, count in sorted(
            language_counts.items(),
            key=lambda item: (-item[1], item[0].lower()),
        )
    ]

    return {
        "repository_path": str(root),
        "languages_detected": len(languages),
        "total_source_files": sum(language_counts.values()),
        "languages": languages,
        "skipped_files": skipped_files,
    }
