"""Check a local locked Linux wheelhouse before an offline MLflow image build."""

import argparse
from email.parser import BytesHeaderParser
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[5]
RULE = re.compile(r"^([A-Za-z0-9_.-]+)==([^\s]+)")
LOCK = ROOT / "tasks/researchlab-release-review/environment/requirements.lock"


def _canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def inventory_locked(raw):
    locked, selected = {}, None
    for line in raw.decode("utf-8").splitlines():
        identity = RULE.match(line)
        if identity:
            selected = (_canonical(identity[1]), identity[2])
            if selected in locked:
                raise ValueError("Unexpected repeated package pin")
            locked[selected] = set()
        permitted = re.findall(r"--hash=sha256:([a-f0-9]{64})", line)
        if permitted:
            if selected is None:
                raise ValueError("A declared hash does not follow any pinned package")
            locked[selected].update(permitted)
    if not locked or not all(locked.values()):
        raise ValueError("The portable image requires complete hash-locked wheel identities")
    return locked


def inventory_wheels(wheels, locked):
    matches = {}
    for wheel in sorted(wheels.glob("*.whl")):
        if wheel.is_symlink() or not wheel.is_file():
            raise ValueError("Use a regular local wheel file")
        raw_digest = sha256(wheel.read_bytes()).hexdigest()
        with ZipFile(wheel) as source:
            metadata, = [path for path in source.namelist() if path.endswith(".dist-info/METADATA")]
            fields = BytesHeaderParser().parsebytes(source.read(metadata), headersonly=True)
        identity = (_canonical(fields["Name"]), fields["Version"])
        if raw_digest not in locked.get(identity, ()):
            raise ValueError(f"Wheel is not permitted by the frozen requirements lock: {wheel.name}")
        matches[wheel.name] = {"name": identity[0], "version": identity[1], "sha256": raw_digest}
    return matches


def prepare(wheels, output):
    lock = LOCK.read_bytes()
    pins = inventory_locked(lock)
    cached = inventory_wheels(wheels, pins)
    present = {(item["name"], item["version"]) for item in cached.values()}
    missing = [f"{name}=={version}" for name, version in sorted(pins.keys() - present)]
    report = {"lock_sha256": sha256(lock).hexdigest(), "required": len(pins), "wheels": cached, "missing": missing}
    if missing or output is None:
        return report
    output.mkdir(parents=True, exist_ok=False)
    (output / "wheels").mkdir()
    for name, pin in cached.items():
        shutil.copyfile(wheels / name, output / "wheels" / name)
        if sha256((output / "wheels" / name).read_bytes()).hexdigest() != pin["sha256"]:
            raise ValueError("Unexpected wheel byte change during staging")
    (output / "requirements.lock").write_bytes(lock)
    shutil.copyfile(Path(__file__).with_name("Dockerfile"), output / "Dockerfile")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not args.wheelhouse.is_dir():
        parser.error("Supply an existing local wheelhouse")
    report = prepare(args.wheelhouse, args.output)
    print(json.dumps(report, indent=2, sort_keys=True))
    if report["missing"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
