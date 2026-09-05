"""Allowed-root sandbox for controlled filesystem operations."""

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import shutil
from typing import Any


class FilesystemSecurityError(PermissionError):
    """Raised when a path is outside the configured filesystem sandbox."""


@dataclass(frozen=True)
class FilesystemLimits:
    max_read_size: int = 1_048_576
    max_write_size: int = 1_048_576
    max_directory_entries: int = 100


class FilesystemService:
    def __init__(self, allowed_roots: tuple[Path, ...], limits: FilesystemLimits | None = None) -> None:
        if not allowed_roots:
            raise ValueError("At least one allowed filesystem root is required")
        self.allowed_roots = tuple(path.expanduser().resolve() for path in allowed_roots)
        self.limits = limits or FilesystemLimits()
        if any(value <= 0 for value in (
            self.limits.max_read_size,
            self.limits.max_write_size,
            self.limits.max_directory_entries,
        )):
            raise ValueError("Filesystem limits must be positive")
        for root in self.allowed_roots:
            root.mkdir(parents=True, exist_ok=True)

    def resolve_allowed(self, path: str) -> Path:
        if not isinstance(path, str) or not path.strip():
            raise ValueError("Path must be a non-empty string")
        raw_path = Path(path).expanduser()
        if raw_path.is_absolute():
            candidate = raw_path.resolve(strict=False)
        else:
            candidate = (self.allowed_roots[0] / raw_path).resolve(strict=False)
        if not any(candidate == root or root in candidate.parents for root in self.allowed_roots):
            raise FilesystemSecurityError("Path is outside configured allowed roots")
        return candidate

    def list_directory(self, path: str = ".") -> list[dict[str, Any]]:
        directory = self.resolve_allowed(path)
        if not directory.is_dir():
            raise NotADirectoryError(path)
        entries = sorted(directory.iterdir(), key=lambda item: item.name.lower())
        if len(entries) > self.limits.max_directory_entries:
            raise ValueError("Directory contains too many entries")
        return [self._info(entry) for entry in entries]

    def read_file(self, path: str, encoding: str = "utf-8") -> str:
        file_path = self.resolve_allowed(path)
        self._require_file(file_path)
        size = file_path.stat().st_size
        if size > self.limits.max_read_size:
            raise ValueError("File exceeds maximum read size")
        try:
            return file_path.read_text(encoding=encoding)
        except UnicodeError as error:
            raise ValueError("File is not valid text for the requested encoding") from error

    def file_info(self, path: str) -> dict[str, Any]:
        return self._info(self.resolve_allowed(path))

    def create_file(self, path: str, content: str = "", encoding: str = "utf-8") -> dict[str, Any]:
        file_path = self.resolve_allowed(path)
        if file_path.exists():
            raise FileExistsError(path)
        self._write(file_path, content, encoding, overwrite=False)
        return self._info(file_path)

    def write_file(self, path: str, content: str, encoding: str = "utf-8", overwrite: bool = False) -> dict[str, Any]:
        file_path = self.resolve_allowed(path)
        self._write(file_path, content, encoding, overwrite=overwrite)
        return self._info(file_path)

    def copy_file(self, source: str, destination: str, overwrite: bool = False) -> dict[str, Any]:
        source_path = self.resolve_allowed(source)
        destination_path = self.resolve_allowed(destination)
        self._require_file(source_path)
        if destination_path.exists() and not overwrite:
            raise FileExistsError(destination)
        if source_path.stat().st_size > self.limits.max_write_size:
            raise ValueError("Source file exceeds maximum write size")
        destination_path.parent.mkdir(parents=False, exist_ok=True)
        shutil.copy2(source_path, destination_path)
        return self._info(destination_path)

    def move_file(self, source: str, destination: str, overwrite: bool = False) -> dict[str, Any]:
        source_path = self.resolve_allowed(source)
        destination_path = self.resolve_allowed(destination)
        self._require_file(source_path)
        if destination_path.exists() and not overwrite:
            raise FileExistsError(destination)
        destination_path.parent.mkdir(parents=False, exist_ok=True)
        if destination_path.exists():
            destination_path.unlink()
        shutil.move(str(source_path), str(destination_path))
        return self._info(destination_path)

    def rename_file(self, path: str, new_name: str) -> dict[str, Any]:
        source_path = self.resolve_allowed(path)
        self._require_file(source_path)
        if Path(new_name).name != new_name:
            raise ValueError("new_name must be a filename, not a path")
        destination_path = self.resolve_allowed(str(source_path.parent / new_name))
        if destination_path.exists():
            raise FileExistsError(new_name)
        source_path.rename(destination_path)
        return self._info(destination_path)

    def delete_file(self, path: str) -> bool:
        file_path = self.resolve_allowed(path)
        self._require_file(file_path)
        file_path.unlink()
        return True

    def create_directory(self, path: str) -> dict[str, Any]:
        directory = self.resolve_allowed(path)
        if directory.exists():
            raise FileExistsError(path)
        directory.mkdir(parents=False)
        return self._info(directory)

    def delete_directory(self, path: str) -> bool:
        directory = self.resolve_allowed(path)
        if not directory.is_dir():
            raise NotADirectoryError(path)
        if directory == self.allowed_roots[0] or directory in self.allowed_roots:
            raise FilesystemSecurityError("Configured roots cannot be deleted")
        directory.rmdir()
        return True

    def _write(self, path: Path, content: str, encoding: str, overwrite: bool) -> None:
        if not isinstance(content, str):
            raise ValueError("File content must be text")
        if len(content.encode(encoding)) > self.limits.max_write_size:
            raise ValueError("Content exceeds maximum write size")
        if path.exists() and not overwrite:
            raise FileExistsError(str(path))
        path.parent.mkdir(parents=False, exist_ok=True)
        path.write_text(content, encoding=encoding)

    @staticmethod
    def _require_file(path: Path) -> None:
        if not path.exists():
            raise FileNotFoundError(str(path))
        if not path.is_file():
            raise IsADirectoryError(str(path))

    @staticmethod
    def _info(path: Path) -> dict[str, Any]:
        stat = path.stat()
        return {
            "name": path.name,
            "path": str(path),
            "type": "directory" if path.is_dir() else "file",
            "size": stat.st_size,
            "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
        }
