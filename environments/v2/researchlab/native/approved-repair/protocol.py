"""Apply only the file replacements admitted by the frozen ResearchLab worktree."""

from hashlib import sha256
import json
from pathlib import Path
import re
import stat


PREFIX = "repositories/evaluation-platform/src/eval_platform/"
APPROVED = {
    PREFIX + "runners/schedule.py": ("candidate_schedule", "schedule"),
    PREFIX + "aggregation/results.py": ("candidate_results", "evaluate"),
    PREFIX + "reporting/lineage.py": ("candidate_lineage", "lineage"),
}
MAX_FILE = 131072
MAX_TOTAL = 524288
MAX_BUNDLE = 6 * MAX_TOTAL
HEX_DIGEST = re.compile(r"sha256:[a-f0-9]{64}")


def digest(payload):
    return "sha256:" + sha256(payload).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, separators=(",", ":"), sort_keys=True, allow_nan=False) + "\n").encode()


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("Repeated JSON field")
    return values


def read_json(payload):
    return json.loads(payload.decode("utf-8"), object_pairs_hook=_unique)


def frozen_files(root):
    files = {}
    for relative in sorted(APPROVED):
        location = Path(root)
        components = Path(relative).parts
        for component in components[:-1]:
            location /= component
            if not stat.S_ISDIR(location.lstat().st_mode):
                raise ValueError("Frozen worktree ancestor must be a directory")
        location /= components[-1]
        status = location.lstat()
        if not stat.S_ISREG(status.st_mode) or status.st_nlink != 1 or status.st_size > MAX_FILE:
            raise ValueError("Frozen editable file must be a bounded regular file")
        files[relative] = location.read_bytes()
    return files


def replacements(bundle_raw, base_files, frozen_digests):
    if set(base_files) != set(APPROVED) or {path: digest(raw) for path, raw in base_files.items()} != frozen_digests:
        raise ValueError("Base files do not match the frozen editable paths")
    if len(bundle_raw) > MAX_BUNDLE:
        raise ValueError("Bundle envelope exceeds the size limit")
    document = read_json(bundle_raw)
    if not isinstance(document, list) or len(document) > 32:
        raise ValueError("Expected at most 32 source replacements")
    patched = {}
    for row in document:
        if not isinstance(row, dict) or set(row) != {"path", "base_digest", "result_digest", "content"}:
            raise ValueError("Unexpected replacement fields")
        path, content = row["path"], row["content"]
        if not isinstance(path, str) or path not in base_files or path in patched:
            raise ValueError("Replacement path is outside the exact frozen worktree or repeated")
        if not isinstance(content, str) or "\r" in content or "\x00" in content:
            raise ValueError("Replacement source must be UTF-8 with LF")
        raw = content.encode("utf-8")
        expected = row["result_digest"]
        if (len(raw) > MAX_FILE or row["base_digest"] != frozen_digests[path] or not isinstance(expected, str)
                or not HEX_DIGEST.fullmatch(expected) or digest(raw) != expected):
            raise ValueError("Source replacement exceeds limits or its base/result digest is invalid")
        patched[path] = raw
    if sum(len(raw) for raw in patched.values()) > MAX_TOTAL or list(patched) != sorted(patched):
        raise ValueError("Replacement bundle exceeds byte limits or is not sorted by path")
    return {**base_files, **patched}
