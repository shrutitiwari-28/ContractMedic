
import logging
import stat
import uuid
import zipfile
import zlib

from pathlib import Path, PurePosixPath

from fastapi import HTTPException, UploadFile


logger = logging.getLogger("contractmedic.upload")

UPLOAD_DIR = Path(__file__).resolve().parents[2] / "data" / "uploads"
EXTRACT_DIR = Path(__file__).resolve().parents[2] / "data" / "repositories"

MAX_UPLOAD_SIZE = 50 * 1024 * 1024
MAX_FILES = 5000
MAX_UNCOMPRESSED_SIZE = 200 * 1024 * 1024
MAX_FILE_SIZE = 50 * 1024 * 1024
MAX_COMPRESSION_RATIO = 100
CHUNK_SIZE = 1024 * 1024


def validate_zip_archive(archive: zipfile.ZipFile) -> None:
    members = archive.infolist()

    if not members or not any(not member.is_dir() for member in members):
        raise HTTPException(400, "ZIP archive contains no files.")

    if len(members) > MAX_FILES:
        raise HTTPException(400, "ZIP archive contains too many entries.")

    total_uncompressed = 0
    seen_paths = set()
    file_paths = set()
    directory_paths = set()

    for member in members:
        name = member.filename.replace("\\", "/")
        path = PurePosixPath(name)

        if (
            not name
            or "\x00" in name
            or name.startswith("/")
            or path.is_absolute()
            or not path.parts
            or ".." in path.parts
            or (len(name) >= 2 and name[1] == ":")
        ):
            raise HTTPException(400, "ZIP contains an unsafe file path.")

        normalized_name = str(path).casefold()
        is_directory = member.is_dir()

        if normalized_name in seen_paths:
            raise HTTPException(400, "ZIP contains duplicate file paths.")

        if is_directory and normalized_name in file_paths:
            raise HTTPException(400, "ZIP contains conflicting file paths.")

        if not is_directory and normalized_name in directory_paths:
            raise HTTPException(400, "ZIP contains conflicting file paths.")

        parent = path.parent

        while parent != PurePosixPath("."):
            parent_name = str(parent).casefold()

            if parent_name in file_paths:
                raise HTTPException(400, "ZIP contains conflicting file paths.")

            directory_paths.add(parent_name)
            parent = parent.parent

        if not is_directory:
            file_paths.add(normalized_name)
        else:
            directory_paths.add(normalized_name)

        seen_paths.add(normalized_name)

        if member.flag_bits & 0x1:
            raise HTTPException(400, "Encrypted ZIP entries are not supported.")

        unix_mode = member.external_attr >> 16
        file_type = stat.S_IFMT(unix_mode)

        if stat.S_ISLNK(unix_mode):
            raise HTTPException(400, "ZIP symlinks are not supported.")

        if file_type not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise HTTPException(400, "ZIP contains an unsupported special file.")

        if member.is_dir() and file_type == stat.S_IFREG:
            raise HTTPException(400, "ZIP contains an invalid directory entry.")

        if not member.is_dir() and file_type == stat.S_IFDIR:
            raise HTTPException(400, "ZIP contains an invalid file entry.")

        if member.file_size > MAX_FILE_SIZE:
            raise HTTPException(400, "A ZIP entry exceeds the per-file size limit.")

        if member.compress_type not in (
            zipfile.ZIP_STORED,
            zipfile.ZIP_DEFLATED,
        ):
            raise HTTPException(400, "Unsupported ZIP compression method.")

        if member.file_size > 0:
            if member.compress_size == 0:
                raise HTTPException(400, "ZIP contains an invalid compressed entry.")

            ratio = member.file_size / member.compress_size

            if ratio > MAX_COMPRESSION_RATIO:
                raise HTTPException(400, "ZIP compression ratio is too high.")

        if not member.is_dir():
            total_uncompressed += member.file_size

            if total_uncompressed > MAX_UNCOMPRESSED_SIZE:
                raise HTTPException(400, "ZIP expands beyond the allowed size.")

    actual_total = 0

    try:
        for member in members:
            if member.is_dir():
                continue

            actual_file_size = 0

            with archive.open(member, "r") as source:
                while chunk := source.read(CHUNK_SIZE):
                    actual_file_size += len(chunk)
                    actual_total += len(chunk)

                    if actual_file_size > MAX_FILE_SIZE:
                        raise HTTPException(
                            400,
                            "A ZIP entry exceeds the per-file size limit.",
                        )

                    if actual_total > MAX_UNCOMPRESSED_SIZE:
                        raise HTTPException(
                            400,
                            "ZIP expands beyond the allowed size.",
                        )

            if actual_file_size != member.file_size:
                raise HTTPException(
                    400,
                    "ZIP entry size does not match its metadata.",
                )

    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error):
        raise HTTPException(
            400,
            "ZIP contains corrupted or unsupported file data.",
        )


async def save_repository_zip(file: UploadFile) -> dict:
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(400, "Only ZIP files are accepted.")

    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

    upload_id = str(uuid.uuid4())
    destination = UPLOAD_DIR / f"{upload_id}.zip"
    total_size = 0

    try:
        with destination.open("wb") as output:
            while chunk := await file.read(CHUNK_SIZE):
                total_size += len(chunk)

                if total_size > MAX_UPLOAD_SIZE:
                    raise HTTPException(
                        413,
                        "ZIP file exceeds the 50 MB upload limit.",
                    )

                output.write(chunk)

        if total_size == 0:
            raise HTTPException(400, "Uploaded ZIP file is empty.")

        try:
            with zipfile.ZipFile(destination, "r") as archive:
                validate_zip_archive(archive)

        except zipfile.BadZipFile:
            raise HTTPException(400, "Uploaded file is not a valid ZIP archive.")

        logger.info(
            "Repository ZIP uploaded: %s bytes, upload_id=%s",
            total_size,
            upload_id,
        )

        return {
            "upload_id": upload_id,
            "filename": file.filename,
            "size_bytes": total_size,
            "status": "uploaded",
        }

    except Exception:
        destination.unlink(missing_ok=True)
        raise

    finally:
        await file.close()


def extract_repository_zip(upload_id: str) -> dict:
    import shutil
    import uuid
    from pathlib import PurePosixPath

    from fastapi import HTTPException

    try:
        parsed_id = uuid.UUID(upload_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="Invalid upload ID.")

    archive_path = UPLOAD_DIR / f"{parsed_id}.zip"

    if not archive_path.is_file():
        raise HTTPException(status_code=404, detail="Uploaded repository ZIP not found.")

    EXTRACT_DIR.mkdir(parents=True, exist_ok=True)
    extraction_path = EXTRACT_DIR / str(parsed_id)

    try:
        if extraction_path.exists():
            raise HTTPException(status_code=409, detail="Repository has already been extracted.")

        with zipfile.ZipFile(archive_path, "r") as validation_archive:
            validate_zip_archive(validation_archive)
        extraction_path.mkdir(exist_ok=False)

        files_extracted = 0
        bytes_extracted = 0

        with zipfile.ZipFile(archive_path, "r") as archive:
            for member in archive.infolist():
                if member.is_dir():
                    continue

                relative_path = PurePosixPath(member.filename.replace("\\", "/"))

                if relative_path.is_absolute() or ".." in relative_path.parts:
                    raise ValueError("Unsafe archive path.")

                destination = extraction_path.joinpath(*relative_path.parts)
                destination.parent.mkdir(parents=True, exist_ok=True)

                try:
                    destination.resolve().relative_to(extraction_path.resolve())
                except ValueError:
                    raise ValueError("Archive path escapes extraction directory.")

                file_bytes = 0

                with archive.open(member, "r") as source, destination.open("xb") as target:
                    while True:
                        chunk = source.read(1024 * 1024)
                        if not chunk:
                            break

                        file_bytes += len(chunk)
                        bytes_extracted += len(chunk)

                        if file_bytes > MAX_FILE_SIZE or bytes_extracted > MAX_UNCOMPRESSED_SIZE:
                            raise ValueError("Extracted data exceeds allowed size.")

                        target.write(chunk)

                if file_bytes != member.file_size:
                    raise ValueError("Extracted file size does not match archive metadata.")

                files_extracted += 1

        return {
            "upload_id": str(parsed_id),
            "extraction_path": str(extraction_path),
            "files_extracted": files_extracted,
            "bytes_extracted": bytes_extracted,
            "status": "extracted",
        }

    except HTTPException:
        raise
    except Exception as exc:
        if extraction_path.exists():
            shutil.rmtree(extraction_path, ignore_errors=True)
        raise HTTPException(status_code=400, detail=f"Repository extraction failed: {exc}")
