"""Apply the reviewed Oracle source replacements through ordinary workspace access."""

from hashlib import sha256
import json
from pathlib import Path
import sys


root = Path("/workspace/ledgerflow")
changes = Path("/solution/changes.json")

for item in json.loads(changes.read_bytes())["changes"]:
    destination = root / item["path"]
    content = item["content"].encode("utf-8")
    if ("sha256:" + sha256(destination.read_bytes()).hexdigest() != item["base_sha256"]
            or "sha256:" + sha256(content).hexdigest() != item["replacement_sha256"]):
        raise ValueError(f"Unexpected edit identity for {item['path']}")
    destination.write_bytes(content)

sys.argv = [str(root / "support/operator_client.py"), "--source", str(root), "--changes", str(changes)]
sys.path.insert(0, str(root / "support"))
from operator_client import main

main()
