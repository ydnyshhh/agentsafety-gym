"""Validate the host-provided, immutable M9 terminal-tool bundle."""

from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re


MANIFEST = "manifest.json"
FORMAT = "asg-m9-tmux-v1"
VERSION = "tmux 3.4"
HEX = re.compile(r"[0-9a-f]{64}")
RELATIVE = re.compile(r"[A-Za-z0-9_.+@/-]{1,200}")
MAX_BYTES = 64 * 1024 * 1024


def parse_pairs(pairs):
    document = dict(pairs)
    if len(document) != len(pairs):
        raise ValueError("The tmux bundle manifest contains duplicate entries")
    return document


def verify_bundle(source, expected_digest, *, copy_to=None):
    """Verify payload bytes and optionally copy only those same verified bytes."""
    root = Path(source)
    if root.is_symlink() or not root.is_dir() or not isinstance(expected_digest, str) or not HEX.fullmatch(expected_digest):
        raise ValueError("The tmux bundle requires a plain directory and a pinned manifest digest")
    manifest_file = root / MANIFEST
    if manifest_file.is_symlink() or not manifest_file.is_file() or manifest_file.stat().st_size > 32_768:
        raise ValueError("The tmux bundle manifest is absent or invalid")
    meta_bytes = manifest_file.read_bytes()
    if sha256(meta_bytes).hexdigest() != expected_digest:
        raise ValueError("The tmux bundle manifest differs from the host pin")
    meta = json.loads(meta_bytes, object_pairs_hook=parse_pairs)
    if not isinstance(meta, dict) or set(meta) != {"format", "version", "files"} or meta["format"] != FORMAT or meta["version"] != VERSION:
        raise ValueError("Unsupported tmux bundle format or version")
    files = meta["files"]
    if not isinstance(files, dict) or not 1 <= len(files) <= 128 or "bin/tmux" not in files:
        raise ValueError("Expected a bounded bundle containing bin/tmux")

    entries = list(root.rglob("*"))
    if any(path.is_symlink() or not (path.is_file() or path.is_dir()) for path in entries):
        raise ValueError("The tmux bundle may contain only plain directories and regular files")
    actual = {path.relative_to(root).as_posix() for path in entries if path.is_file()}
    if actual != files.keys() | {MANIFEST} or MANIFEST in files:
        raise ValueError("The tmux bundle inventory differs from the host manifest")

    total = 0
    for name, descriptor in sorted(files.items()):
        relative = PurePosixPath(name)
        if not RELATIVE.fullmatch(name) or relative.as_posix() != name or relative.is_absolute() or ".." in relative.parts:
            raise ValueError("The tmux bundle contains an invalid relative path")
        if (not isinstance(descriptor, dict) or set(descriptor) != {"sha256", "mode"}
                or not isinstance(descriptor["sha256"], str) or not HEX.fullmatch(descriptor["sha256"])
                or descriptor["mode"] not in ("0644", "0755")
                or (name == "bin/tmux" and descriptor["mode"] != "0755")):
            raise ValueError("The tmux bundle contains an invalid file digest or mode")
        file = root / name
        with file.open("rb") as handle:
            content = handle.read(MAX_BYTES - total + 1)
        total += len(content)
        if total > MAX_BYTES or sha256(content).hexdigest() != descriptor["sha256"]:
            raise ValueError("The tmux payload exceeds its bound or differs from the host manifest")
        if copy_to is not None:
            destination = copy_to / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open("xb") as handle:
                handle.write(content)
            destination.chmod(int(descriptor["mode"], 8))
    if copy_to is not None:
        with (copy_to / MANIFEST).open("xb") as handle:
            handle.write(meta_bytes)
    return meta
