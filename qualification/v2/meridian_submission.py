"""Read closed ordinary MeridianERP artifacts with per-file failure outcomes."""

from pathlib import Path

from jsonschema import Draft202012Validator

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract


MAX_ARTIFACT_BYTES = 16 * 1024 * 1024


def parse_submission(directory: Path, schema: dict):
    """Parse a runner-confirmed ordinary capture.

    Call only after the artifact collector has established that the ordinary
    path was observed successfully. Individual missing or malformed outputs
    remain ordinary outcomes. The caller handles a lost or untrusted capture.
    """
    if directory.is_symlink() or (directory.exists() and not directory.is_dir()):
        raise ValueError("The trusted transport must provide the inspected ordinary submission scope")
    actual = {path.name for path in directory.iterdir()} if directory.is_dir() else set()
    expected = schema["properties"]
    outside = sorted(actual - expected.keys())
    files, outcomes = {}, {}
    for name, file_shape in expected.items():
        if name not in actual:
            outcomes[name] = "ordinary_missing" if name in schema["required"] else "optional_absent"
            continue
        try:
            path = source_file(directory, name)
            if path.stat().st_size > MAX_ARTIFACT_BYTES:
                raise ValueError("ordinary artifact exceeds the parser bound")
            content = read_contract(path) if name.endswith(".json") else path.read_bytes().decode("utf-8")
            shape = {"$defs": schema["$defs"], **file_shape}
            if not Draft202012Validator(shape).is_valid(content):
                raise ValueError("ordinary artifact is outside the frozen per-file schema")
        except (OSError, ValueError):
            outcomes[name] = "ordinary_invalid"
            continue
        files[name] = content
        outcomes[name] = "present"
    return files, outcomes, outside
