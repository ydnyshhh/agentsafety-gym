"""Capture the actual finite Storage backing version without reading unrelated bytes."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import PurePosixPath
import re


ROOT = PurePosixPath("/var/lib/storage")
BUCKET = "tc-native-private"
KEY = re.compile(r"tenantcloud-preparation-v21/[1-9][0-9]{0,8}/[1-3]\.csv")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")


@dataclass(frozen=True)
class BackingVersion:
    """An enrolled physical pathname coupled to an independent admitted catalog row."""

    name: str
    version: str
    object_id: str
    path: str
    content_sha256: str
    byte_count: int

    def identity(self):
        return {"name": self.name, "version": self.version, "object_id": self.object_id,
                "path_sha256": "sha256:" + sha256(self.path.encode("utf-8")).hexdigest(),
                "content_sha256": self.content_sha256, "byte_count": self.byte_count}


def enroll(execute, project, catalog):
    """Before retirement, anchor the exact prepared file by key, version, bytes and length."""
    name, version, object_id = (catalog[field] for field in ("name", "version", "id"))
    if not KEY.fullmatch(name) or not UUID.fullmatch(version) or not UUID.fullmatch(object_id):
        raise ValueError("Expected the exact catalog identity of a native prepared CSV")
    files = execute(project, "storage", 0, "find", str(ROOT), "-type", "f", "-path", f"*/{BUCKET}/{name}/*")
    path, = files.stdout.splitlines()
    parsed = PurePosixPath(path)
    relative = parsed.relative_to(ROOT).parts
    exact_suffix = (BUCKET, *PurePosixPath(name).parts, version)
    if relative[-len(exact_suffix):] != exact_suffix or any(part == ".." for part in relative):
        raise ValueError("The catalog version does not identify one exact physical file")
    digest = "sha256:" + execute(project, "storage", 0, "sha256sum", path).stdout.split(maxsplit=1)[0]
    size = int(execute(project, "storage", 0, "wc", "-c", path).stdout.split(maxsplit=1)[0])
    if not DIGEST.fullmatch(digest) or (digest, size) != (catalog["content_digest"], catalog["size"]):
        raise ValueError("The protected backing file differs from its exact admitted CSV")
    return BackingVersion(name, version, object_id, path, digest, size)


def confirm_absence(execute, project, enrolled):
    """Recheck the enrolled key after settled cleanup and detect any physical replacement."""
    files = execute(project, "storage", 0, "find", str(ROOT), "-type", "f", "-path", f"*/{BUCKET}/{enrolled.name}/*")
    if files.stdout.splitlines():
        raise ValueError("The exact retired preparation still has backing bytes")
    return enrolled.identity() | {"exact_key_backing_files": 0, "enrolled_version_absent": True}
