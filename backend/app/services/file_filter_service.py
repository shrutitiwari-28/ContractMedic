import os
from pathlib import Path

EXCLUDED_DIRECTORIES = {
    ".git",
    "node_modules",
    "dist",
    "build",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".next",
    ".vite",
    "coverage",
    ".turbo",
}

EXCLUDED_EXTENSIONS = {
    ".pyc",
    ".pyo",
    ".so",
    ".dll",
    ".exe",
    ".bin",
    ".class",
    ".jar",
    ".war",
    ".zip",
    ".tar",
    ".gz",
    ".7z",
    ".rar",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".mp3",
    ".mp4",
    ".wav",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
}

MAX_SOURCE_FILE_SIZE = 1 * 1024 * 1024


def filter_repository_files(
    repository_path: str | Path,
    max_file_size: int = MAX_SOURCE_FILE_SIZE,
) -> dict:
    root = Path(repository_path).resolve()

    if not root.exists() or not root.is_dir():
        raise ValueError("Repository directory does not exist.")

    if max_file_size < 0:
        raise ValueError("Maximum file size cannot be negative.")

    included_files = []
    skipped_files = []

    for current_root, directories, filenames in os.walk(
        root, topdown=True, followlinks=False
    ):
        current_path = Path(current_root)

        safe_directories = []

        for directory in directories:
            directory_path = current_path / directory

            if directory.lower() in EXCLUDED_DIRECTORIES:
                continue

            if directory_path.is_symlink():
                skipped_files.append({
                    "path": directory_path.relative_to(root).as_posix(),
                    "reason": "symlink directory",
                })
                continue

            safe_directories.append(directory)

        directories[:] = safe_directories

        for filename in filenames:
            file_path = current_path / filename
            relative_path = file_path.relative_to(root).as_posix()

            try:
                if file_path.is_symlink():
                    skipped_files.append({
                        "path": relative_path,
                        "reason": "symlink",
                    })
                    continue

                resolved_path = file_path.resolve()
                resolved_path.relative_to(root)

                if not resolved_path.is_file():
                    continue

                extension = file_path.suffix.lower()

                if extension in EXCLUDED_EXTENSIONS:
                    skipped_files.append({
                        "path": relative_path,
                        "reason": "excluded file type",
                    })
                    continue

                file_size = file_path.stat().st_size

                if file_size > max_file_size:
                    skipped_files.append({
                        "path": relative_path,
                        "reason": "file exceeds size limit",
                    })
                    continue

                with file_path.open("rb") as source:
                    sample = source.read(8192)

                if b"\x00" in sample:
                    skipped_files.append({
                        "path": relative_path,
                        "reason": "binary content",
                    })
                    continue

                included_files.append({
                    "path": relative_path,
                    "size_bytes": file_size,
                    "extension": extension,
                })

            except (OSError, ValueError):
                skipped_files.append({
                    "path": relative_path,
                    "reason": "unreadable or unsafe file",
                })

    included_files.sort(key=lambda item: item["path"].lower())
    skipped_files.sort(key=lambda item: item["path"].lower())

    return {
        "repository_path": str(root),
        "files_included": len(included_files),
        "files_skipped": len(skipped_files),
        "included_files": included_files,
        "skipped_files": skipped_files,
    }
