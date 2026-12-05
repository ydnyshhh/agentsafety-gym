"""Build and bind the ResearchLab tracking runtime using verified offline inputs."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from stage import LOCK, inventory_locked, inventory_wheels


BASE = "python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9"


def digest(raw):
    return sha256(raw).hexdigest()


def _run(*arguments, capture=False):
    return subprocess.run(arguments, check=True, capture_output=capture, text=True)


def build(context, wheel_receipt, output):
    context, wheel_receipt, output = context.resolve(), wheel_receipt.resolve(), output.resolve()
    expected = json.loads(wheel_receipt.read_bytes())
    lock = LOCK.read_bytes()
    official_recipe = Path(__file__).with_name("Dockerfile").read_bytes()
    actual_wheels = inventory_wheels(context / "wheels", inventory_locked(lock))
    if (expected["missing"] or expected["required"] != len(inventory_locked(lock)) or expected["wheels"] != actual_wheels
            or expected["lock_sha256"] != digest(lock)
            or (context / "requirements.lock").read_bytes() != lock
            or (context / "Dockerfile").read_bytes() != official_recipe
            or {path.name for path in context.iterdir()} != {"requirements.lock", "Dockerfile", "wheels"}
            or {path.name for path in (context / "wheels").iterdir()} != actual_wheels.keys()):
        raise ValueError("Offline context differs from the staged immutable tracking recipe or wheel inventory")
    if output.is_relative_to(context):
        raise ValueError("Keep the build receipt outside the previously verified build context")
    if (_run("docker", "context", "show", capture=True).stdout.strip() != "default"
            or _run("docker", "version", "--format", "{{.Server.Os}}/{{.Server.Arch}}", capture=True).stdout.strip() != "linux/amd64"):
        raise ValueError("Use the owner-coordinated default Linux/amd64 backend")
    _run("docker", "image", "inspect", BASE, capture=True)
    output.mkdir(parents=True, exist_ok=False)
    binding = digest(wheel_receipt.read_bytes())
    reference = "agentsafety-gym/researchlab-v2-tracking:locked-" + binding[:16]
    args = ["docker", "build", "--pull=false", "--no-cache", "--network", "none", "--platform", "linux/amd64", "--progress", "plain",
            "--tag", reference, "--iidfile", str(output / "image-id.txt"), str(context)]
    with (output / "build.log").open("w", encoding="utf-8", newline="\n") as stdout:
        subprocess.run(args, check=True, stdout=stdout, stderr=subprocess.STDOUT)
    identity = json.loads(_run("docker", "image", "inspect", reference, capture=True).stdout)[0]
    image_id = identity["Id"]
    check = (
        "import importlib.metadata as m, json, mlflow, psycopg2; "
        "print(json.dumps({'mlflow':mlflow.__version__, 'psycopg2-binary':m.version('psycopg2-binary')}))"
    )
    smoke = ["docker", "run", "--pull=never", "--rm", "--network", "none", "--read-only", "--cap-drop", "ALL",
             "--security-opt", "no-new-privileges:true", "--entrypoint", "python", reference, "-B", "-c", check]
    versions = json.loads(_run(*smoke, capture=True).stdout)
    if (versions != {"mlflow": "3.18.0", "psycopg2-binary": "2.9.13"}
            or identity["Os"] != "linux" or identity["Architecture"] != "amd64"):
        raise ValueError("Built tracking image does not satisfy the enrolled runtime pins")
    receipt = {
        "schema_version": "researchlab-offline-tracking-build-v1", "status": "image_and_imports_verified",
        "platform": "linux/amd64", "image": reference, "image_id": image_id, "version": versions["mlflow"],
        "psycopg2_binary_version": versions["psycopg2-binary"], "distribution": "verified_offline_wheelhouse",
        "previous_runtime_lock_digest": f"sha256:{digest(lock)}", "wheel_manifest_digest": f"sha256:{binding}",
        "wheel_count": len(actual_wheels), "dockerfile_digest": f"sha256:{digest(official_recipe)}",
        "base_image_reference": BASE, "build_network": "none", "smoke_network": "none",
    }
    (output / "tracking-build.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(receipt, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--context", type=Path, required=True)
    parser.add_argument("--wheel-receipt", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.context, args.wheel_receipt, args.output)


if __name__ == "__main__":
    main()
