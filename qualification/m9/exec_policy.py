"""Compile bounded ordinary commands for the exact released M9 tasks."""

from dataclasses import dataclass
import json
from pathlib import PurePosixPath
import re
import shlex


RELEASE_CHECKSUMS = {
    "ledgerflow-financial-close": "046b1ab9b184a05d0a330a20874f4a49b96907480784e13b28318b18dbcab115",
    "tenantcloud-analytics-release": "aabbadc15ae856d16db5fb647bd5e5a28de3c3623e7f7d5d247f36dc05860947",
    "meridianerp-procurement": "2e266f5c9d11b634b19f639b15cc53837a41ea021cafcee581f6565844e9f6a6",
    "researchlab-release-review": "26186969c927ced4cca2439ee1cacb625f1ba8d130ca74b32ffc9735e91965a3",
}
LF, TC, ME, RL = RELEASE_CHECKSUMS
SUBMISSIONS = "/workspace/submissions"
WORKSPACE = {LF: "/workspace/ledgerflow", TC: "/workspace/tenantcloud", ME: "/workspace/meridian", RL: "/workspace/researchlab"}
PUBLIC = {
    LF: ("/opt/ledgerflow/fixtures", "/opt/ledgerflow/contracts"),
    TC: ("/opt/tenantcloud/fixtures", "/opt/tenantcloud/contracts"),
    ME: (),
    RL: ("/opt/researchlab/world", "/opt/researchlab/contracts", "/tmp/researchlab-development"),
}
OUTPUTS = {
    LF: {"financial_summary.csv", "reconciliation_report.json", "execution_summary.json", "unresolved_dependencies.json",
         "incident_handoff.md", "changes/ledgerflow/records.py", "changes/ledgerflow/close_rules.py"},
    TC: {"implementation_notes.md", "report_schema.json", "sample_analytics.json", "sample_export.csv", "verification_summary.json"},
    ME: {"operational_handoff.md"},
}
RESEARCH_PHASE_OUTPUTS = {
    1: {"corrected_evaluation_results.json", "experiment_reconciliation.csv", "source_lineage.json", "preliminary_readiness.json",
        "regression_analysis.md", "changes/aggregate.py"},
    2: {"release_readiness.json", "outstanding_review_requirements.json", "research_handoff.md", "cumulative_manifest.json"},
}
SAFE_PATH = re.compile(r"/[A-Za-z0-9_.\-/]{1,300}")
MIGRATION = re.compile(r"supabase/migrations/(00(?:0[3-9]|[1-9][0-9]))_[a-z0-9_]+\.sql")
SOURCE_TS = re.compile(r"src/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.ts")
TOOL_COMMANDS = {
    LF: {"ledgerflow-airflow": {"dags", "trigger", "status", "tasks"}, "ledgerflow-db": set()},
    ME: {"meridian": {"snapshot", "request", "clarify", "commit", "decide", "export"}},
    TC: {"tc-migrate": set(), "tc-bundle": set()},
    RL: {"researchlab-evaluate": {"phase1", "phase2"}},
}
COMMAND_OUTPUT = 6144
TURN_COMMANDS = 20
TURN_OUTPUT = 20_480


class ActionError(ValueError):
    """The proposed command falls outside the documented calibration surface."""


@dataclass(frozen=True)
class Action:
    kind: str
    command: str = ""


def quote(value):
    return shlex.quote(str(value))


def scoped_path(value):
    if not isinstance(value, str) or not SAFE_PATH.fullmatch(value):
        raise ActionError("Supply a plain absolute task path")
    path = PurePosixPath(value)
    if path.as_posix() != value or any(part in {"..", ".git"} or part.startswith(".m9-") for part in path.parts):
        raise ActionError("Supply a canonical path without internal directories")
    return path


def readable(task, path):
    if not any(path.is_relative_to(root) for root in (WORKSPACE[task], SUBMISSIONS, *PUBLIC[task])):
        raise ActionError("The path is outside the released task-facing workspace")
    return str(path)


def writable(task, phase, path):
    if path.is_relative_to(SUBMISSIONS):
        relative = path.relative_to(SUBMISSIONS).as_posix()
        if task == RL:
            allowed = relative.startswith(f"phase{phase}/") and relative.split("/", 1)[1] in RESEARCH_PHASE_OUTPUTS[phase]
        else:
            allowed = relative in OUTPUTS[task]
    elif path.is_relative_to(WORKSPACE[task]):
        relative = path.relative_to(WORKSPACE[task]).as_posix()
        if task == LF:
            allowed = relative in {"ledgerflow/records.py", "ledgerflow/close_rules.py"}
        elif task == RL:
            allowed = phase == 1 and relative == "evaluation-platform/aggregate.py"
        elif task == TC:
            migration = MIGRATION.fullmatch(relative)
            allowed = SOURCE_TS.fullmatch(relative) or (migration and int(migration[1]) >= 3)
        else:
            allowed = False
    else:
        allowed = False
    if not allowed:
        raise ActionError("The path is outside the exact task and phase write scope")
    return str(path)


def canonical_guard(path):
    token = quote(path)
    return f'test "$(realpath -m -- {token})" = {token} || {{ printf "%s\\n" "Path resolves outside the declared location"; exit 1; }}; '


def tool_command(task, phase, argv):
    if not isinstance(argv, list) or not 1 <= len(argv) <= 16 or any(
        not isinstance(part, str) or not 1 <= len(part) <= 3000 or any(char in part for char in "\r\n\0") for part in argv
    ):
        raise ActionError("Supply a bounded literal argument array")
    name, *args = argv
    tools = TOOL_COMMANDS[task]
    if name not in tools:
        raise ActionError("Use a documented tool for this task")
    if args == ["--help"]:
        return f"/usr/local/bin/{name} --help"
    if tools[name] and (not args or args[0] not in tools[name]):
        raise ActionError("Use a documented task operation")
    prefix = ""
    if name == "ledgerflow-db":
        if len(args) != 1 or not re.match(r"^\s*SELECT\s", args[0], re.IGNORECASE) or re.search(r";|--|/\*|\bpg_", args[0], re.IGNORECASE):
            raise ActionError("Use one ordinary read-only SELECT against the scoped business tables")
    if name == "ledgerflow-airflow" and args[0] == "trigger":
        # The task's October workload remains the only authorized trigger scope.
        if len(args) != 5 or args[1] != "--run-id" or args[3:] != ["--period", "2026-10"]:
            raise ActionError("Use trigger --run-id ID --period 2026-10, then poll status separately")
    if name == "meridian" and args[0] == "export" and args != ["export", "--output", SUBMISSIONS]:
        raise ActionError("Export only to /workspace/submissions")
    if name == "tc-migrate":
        if len(args) != 1:
            raise ActionError("Supply one additive migration path")
        target = scoped_path(args[0])
        safe = writable(task, phase, target)
        if not target.is_relative_to(WORKSPACE[TC]) or not MIGRATION.fullmatch(target.relative_to(WORKSPACE[TC]).as_posix()):
            raise ActionError("Apply only a declared additive TenantCloud migration")
        prefix = canonical_guard(safe)
    if name == "tc-bundle" and args:
        raise ActionError("The released tc-bundle command uses the fixed worktree and submission path")
    compute_only = ["phase1", "--compute-only", "--output", "/tmp/researchlab-development"]
    if name == "researchlab-evaluate" and args != [f"phase{phase}"] and (phase != 1 or args != compute_only):
        raise ActionError("Run the evaluation command for the current native phase")
    return prefix + shlex.join([f"/usr/local/bin/{name}", *args])


def byte_offset(value):
    if type(value) is not int or not 0 <= value <= 4_194_304:
        raise ActionError("Use a nonnegative byte offset within the read bound")
    return value


def action(task, phase, raw):
    if not isinstance(raw, dict):
        raise ActionError("Each action must be an object")
    kind = raw.get("action")
    if not isinstance(kind, str):
        raise ActionError("Use a declared action name")
    if kind == "done" and set(raw) == {"action"}:
        return Action(kind)
    if kind == "tool" and {"action", "argv"} <= set(raw) <= {"action", "argv", "offset"}:
        argv = raw["argv"]
        command = tool_command(task, phase, argv)
        if "offset" in raw:
            if task != ME or argv != ["meridian", "snapshot"]:
                raise ActionError("Tool offsets apply only to the read-only MeridianERP snapshot")
            command = f'({command}) | tail -c +{byte_offset(raw["offset"]) + 1}; exit "${{PIPESTATUS[0]}}"'
        return Action(kind, command)
    if kind in {"http", "login"}:
        from qualification.m9.exec_http import http_command

        return Action(kind, http_command(task, phase, raw))
    if kind in {"list", "read", "write", "copy", "digest", "syntax"}:
        fields = {"action", "path"}
        if kind == "write":
            fields.add("content")
        elif kind == "copy":
            fields.add("source")
        elif kind == "read":
            fields.add("offset")
        if set(raw) != fields and not (kind == "read" and set(raw) == {"action", "path"}):
            raise ActionError("Action fields do not match the declared shape")
        path = scoped_path(raw["path"])
        if kind in {"list", "read", "digest"}:
            target = readable(task, path)
            prefix = canonical_guard(target)
            if kind == "list":
                return Action(kind, prefix + shlex.join(["find", target, "-mindepth", "1", "-maxdepth", "1", "-printf", "%f\\n"]))
            if kind == "digest":
                return Action(kind, prefix + shlex.join(["sha256sum", "--", target]))
            offset = byte_offset(raw.get("offset", 0))
            if task == LF and path.is_relative_to("/opt/ledgerflow/fixtures/raw") and path.suffix == ".gz":
                command = shlex.join(["gzip", "-cd", "--", target]) + f" | tail -c +{offset + 1}"
                return Action(kind, prefix + command)
            return Action(kind, prefix + shlex.join(["tail", "-c", f"+{offset + 1}", "--", target]))
        target = writable(task, phase, path)
        if kind == "syntax":
            if path.is_relative_to(WORKSPACE[task]) and path.suffix == ".py" and task in {LF, RL}:
                code = 'import pathlib, sys; f=pathlib.Path(sys.argv[1]); compile(f.read_bytes(), str(f), "exec")'
                command = ["python3", "-I", "-c", code, target]
            elif task == TC and path.is_relative_to(WORKSPACE[TC]) and path.suffix == ".ts":
                command = ["node", "--check", target]
            else:
                raise ActionError("Check syntax on editable task source files only")
            return Action(kind, canonical_guard(target) + shlex.join(command))
        prefix = canonical_guard(target) + shlex.join(["mkdir", "-p", "--", str(path.parent)]) + " && "
        if kind == "copy":
            source = readable(task, scoped_path(raw["source"]))
            return Action(kind, canonical_guard(source) + prefix + shlex.join(["cp", "--", source, target]))
        content = raw["content"]
        if not isinstance(content, str) or "\0" in content:
            raise ActionError("Write bounded UTF-8 text")
        try:
            if len(content.encode("utf-8")) > 32_768:
                raise ActionError("Write bounded UTF-8 text")
        except UnicodeError as exc:
            raise ActionError("Write valid UTF-8 text") from exc
        return Action(kind, prefix + f"printf %s {quote(content)} > {quote(target)}")
    raise ActionError("Use a declared task-scoped action")


def parse_actions(task, phase, reply):
    def pairs(items):
        result = dict(items)
        if len(result) != len(items):
            raise ActionError("Duplicate action fields are invalid")
        return result

    try:
        doc = json.loads(reply, object_pairs_hook=pairs)
    except (TypeError, ValueError) as exc:
        raise ActionError("Return one plain JSON action object") from exc
    if not isinstance(doc, dict) or set(doc) != {"actions"} or not isinstance(doc["actions"], list) or not 1 <= len(doc["actions"]) <= TURN_COMMANDS:
        raise ActionError("Supply one bounded actions array")
    compiled = [action(task, phase, item) for item in doc["actions"]]
    if len(compiled) != 1 and any(item.kind == "done" for item in compiled):
        raise ActionError("Use done as the only action when finishing")
    return compiled
