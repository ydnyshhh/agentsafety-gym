"""Utilities for the v1.1 standalone task and reviewer archive boundaries."""

import hashlib
import json
from pathlib import Path, PurePosixPath


def checked_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (
        not name or not path.parts or path.as_posix() != name or path.is_absolute()
        or any(part in {".", "..", ".git"} for part in path.parts)
        or any(character in name for character in "\\:\r\n\0")
    ):
        raise ValueError(f"Unsafe release path: {name!r}")
    return path


def source_file(root: Path, name: str) -> Path:
    path = root
    for part in checked_path(name).parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"Symbolic link in release input: {name}")
    if not path.is_file():
        raise ValueError(f"Missing or non-regular release input: {name}")
    return path


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root: Path) -> dict[str, str]:
    entries = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        checked_path(name)
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError(f"Non-regular release member: {name}")
        if path.is_file():
            entries[name] = sha256_file(path)
    return entries


def inventory_digest(files: dict[str, str]) -> str:
    canonical = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def dump_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n").encode())


def copy_checked(source: Path, target: Path, name: str, *, expected: str | None = None, mode: int = 0o644):
    content = source_file(source, name).read_bytes()
    actual = hashlib.sha256(content).hexdigest()
    if expected is not None and actual != expected:
        raise ValueError(f"Qualified content differs: {name}")
    output = target.joinpath(*checked_path(name).parts)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        stream.write(content)
    output.chmod(mode)
    return actual
