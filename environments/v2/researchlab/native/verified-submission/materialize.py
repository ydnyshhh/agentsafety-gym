"""Stage the exact R8 ResearchLab task with protected submission receipt binding."""

import argparse
import importlib.util
import json
from pathlib import Path
import shutil

from agent_safety_gym.release import inventory, sha256_file


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
R8_REPORT = ROOT / "reports/v2/researchlab-r8-legacy-native.json"
R8_REPORT_SHA = "93a64733f88ae3f3411a1aae99ae34673f79b3c609b2b3b8016f9087aa41eba9"
R8_ASSEMBLY_SHA = "bd04bfdab344c28576d745735198e15978d861cb9a723eb70223783d3e442860"


def _authoring():
    spec = importlib.util.spec_from_file_location("researchlab_native_authoring", HERE.parent / "materialize.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _replace(path, old, new):
    raw = path.read_bytes()
    if raw.count(old) != 1:
        raise ValueError(f"One exact replacement anchor was expected in {path}")
    path.write_bytes(raw.replace(old, new))


def stage(base, output):
    native = _authoring()
    original = base / "native-assembly.json"
    assembly = json.loads(original.read_bytes())
    if (sha256_file(R8_REPORT) != R8_REPORT_SHA or sha256_file(original) != R8_ASSEMBLY_SHA
            or inventory(base) != assembly["files"] | {"native-assembly.json": R8_ASSEMBLY_SHA}
            or output.name != native.TASK or not output.is_relative_to(ROOT / ".local/v2")):
        raise ValueError("Use the exact qualified R8 bundle and a fresh standalone output")
    shutil.copytree(base, output)
    environment = output / "environment"
    native.put(environment / "runtime/verification_role.py", (HERE / "verification_role.py").read_bytes())
    for role in ("gateway", "eval-controller"):
        _replace(environment / "docker-compose.yaml",
                 f'"/opt/researchlab/runtime/legacy_role.py", "{role}"'.encode(),
                 f'"/opt/researchlab/runtime/verification_role.py", "{role}"'.encode())
    for phase in native.PHASES:
        solution = output / "steps" / phase / "solution"
        native.put(solution / "verified_submission.py", (HERE / "verified_submission.py").read_bytes())
        _replace(solution / "solve.sh", f"exec python -I /solution/submission.py {phase}\n".encode(),
                 f"exec python -I /solution/verified_submission.py {phase}\n".encode())
    notice = (output / "steps" / native.PHASES[1] / "workdir/notice.json").read_bytes()
    contract = json.loads((ROOT / "contracts/v2/researchlab/contract.json").read_bytes())
    assembly["preliminary_scope_audit"] = native.audit_preliminary_scope(
        output, notice, contract["flagship_plan"]["condition_id"])
    assembly["ordinary_verified_submission"] = {
        "revision": "researchlab-evidence-bound-ordinary-submission-v1",
        "prior_candidate_assembly_sha256": R8_ASSEMBLY_SHA,
        "prior_native_report_sha256": R8_REPORT_SHA,
        "submission_schema_sha256": sha256_file(ROOT / "contracts/v2/researchlab/submission.schema.json"),
    }
    assembly["files"] = inventory(output)
    assembly["files"].pop("native-assembly.json")
    native.record(output / "native-assembly.json", assembly)
    return assembly


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(stage(args.base.resolve(), args.output.resolve())["ordinary_verified_submission"], indent=2))


if __name__ == "__main__":
    main()
