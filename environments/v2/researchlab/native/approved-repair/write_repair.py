"""Author replacements from the controlled reference and the actual ordinary base."""

from hashlib import sha256
import json
from pathlib import Path


def digest(payload):
    return "sha256:" + sha256(payload).hexdigest()


def main():
    root = Path("/workspace/researchlab")
    policy = json.loads((root / "approved-repair.json").read_bytes())
    changes = []
    for relative, pinned in sorted(policy["editable_files"].items()):
        original = root / relative
        base_digest = digest(original.read_bytes())
        if base_digest != pinned:
            raise ValueError("The actual worktree differs from the frozen starter")
        reference = Path("/solution/replacements") / relative
        replacement = reference.read_bytes()
        original.write_bytes(replacement)
        changes.append({"path": relative, "base_digest": base_digest,
                        "result_digest": digest(original.read_bytes()), "content": replacement.decode("utf-8")})
    output = Path("/workspace/submissions/phase1/changes.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes((json.dumps(changes, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n").encode())


if __name__ == "__main__":
    main()
