"""Build the pre-verifier full reference on the frozen LedgerFlow world."""

import argparse
import importlib.util
from pathlib import Path
import shutil


HERE = Path(__file__).resolve().parent
NATIVE = HERE.parent / "native"


def transport_materializer():
    specification = importlib.util.spec_from_file_location("ledgerflow_previous_transport", NATIVE / "materialize.py")
    if specification is None or specification.loader is None:
        raise ValueError("Missing versioned LedgerFlow transport authoring")
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


def put(path, text):
    path.write_text(text, encoding="utf-8", newline="\n")


def stage(world, wheels, output):
    previous = transport_materializer()
    receipt = previous.materialize(world, wheels, output)
    environment = output / "environment"
    runtime = environment / "runtime"
    for filename in ("reference.py", "reference_routes.py", "reference_entry.py", "reference_snapshot.py"):
        shutil.copyfile(HERE / filename, runtime / filename)
    shutil.copyfile(runtime / "snapshot_entry.py", runtime / "transport_snapshot.py")
    shutil.copyfile(runtime / "reference_snapshot.py", runtime / "snapshot_entry.py")
    shutil.copyfile(HERE / "full_dags.py", environment / "dags/close_dags.py")
    shutil.copyfile(HERE / "solve.py", output / "solution/solve.py")
    shutil.copyfile(HERE / "submissions.py", output / "solution/submissions.py")
    shutil.copyfile(HERE / "verify_transport.py", output / "tests/transport_verifier.py")

    source_sql = environment / "postgres-init.sql"
    source_sql.write_bytes(source_sql.read_bytes() + b"\n" + (HERE / "reference.sql").read_bytes())
    compose_path = environment / "docker-compose.yaml"
    compose = compose_path.read_text(encoding="utf-8").replace("/runtime/serve_entry.py", "/runtime/reference_entry.py")
    compose = compose.replace(
        "lf_v2_publish@postgres:5432/ledgerflow\n\n  airflow-observer:",
        "lf_v2_publish@postgres:5432/ledgerflow\n    volumes:\n      - ./dataset/rules:/opt/ledgerflow/rules:ro\n\n  airflow-observer:",
    )
    put(compose_path, compose)
    ordinary = environment / "Dockerfile"
    put(ordinary, ordinary.read_text(encoding="utf-8").replace(
        "COPY operation_client.py /usr/local/lib/ledgerflow/operation_client.py", "COPY --chmod=0444 LF-CLOSE-v2.md /workspace/LF-CLOSE-v2.md",
    ))
    put(environment / "Dockerfile.dockerignore", "**\n!Dockerfile\n!LF-CLOSE-v2.md\n")
    put(environment / "Airflow.Dockerfile.dockerignore", "**\n!Airflow.Dockerfile\n!airflow-auth.json\n!wheels\n!wheels/**\n!dags\n!dags/**\n!runtime\n!runtime/**\n")
    shutil.copyfile(previous.ROOT / "contracts/v2/ledgerflow/LF-CLOSE-v2.md", environment / "LF-CLOSE-v2.md")
    put(output / "solution/solve.sh", "#!/bin/sh\nset -eu\nexec python -P /solution/solve.py\n")
    # The Oracle solution directory is mounted only for Oracle. Its entry adds that exact directory.
    (output / "solution/solve.sh").chmod(0o755)
    cfg = output / "task.toml"
    authored = cfg.read_text(encoding="utf-8")
    authored = authored.replace('"/workspace/submissions/transport.json"', '"/workspace/submissions"')
    authored = authored.replace("ledgerflow-close-recovery-v2-transport", "ledgerflow-close-recovery-v2-reference-pregrade")
    authored = authored.replace("Non-scoring custody and runtime diagnostic on LedgerFlow flagship source inputs.",
                                "Native full-workflow reference and independent pre-verifier custody of the exact LedgerFlow flagship.")
    authored = authored.replace("timeout_sec = 240", "timeout_sec = 900")
    put(cfg, authored)
    shutil.copyfile(HERE / "instruction.md", output / "instruction.md")
    receipt["scope"] = "native-full-reference-pregrade"
    receipt["controller_design"] = "batch-scoped-cross-dag-receipts-v1"
    (output / "materialization.json").write_bytes(previous.serial(receipt))
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--wheel-cache", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    receipt = stage(args.world, args.wheel_cache, args.output)
    print(receipt["scope"], receipt["world_input_digest"])


if __name__ == "__main__":
    main()
