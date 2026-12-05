"""Stage and check the local Ubuntu tmux tool without modifying a released task."""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import time


EXECUTABLE = Path("/usr/bin/tmux")
LINK = re.compile(r"^\s*(?:(\S+) => )?(/\S+)\s+\(")
TERMINALS = ("screen", "screen-256color", "tmux", "tmux-256color", "xterm", "xterm-256color")
WRAPPER = """#!/bin/sh
set -eu
bundle=$(dirname -- "$(dirname -- "$(readlink -f -- "$0")")")
export TERMINFO_DIRS="$bundle/terminfo${TERMINFO_DIRS:+:$TERMINFO_DIRS}:/etc/terminfo:/lib/terminfo:/usr/share/terminfo"
exec "$bundle/ld-linux-x86-64.so.2" --library-path "$bundle/lib" "$bundle/libexec/tmux" "$@"
"""


def capture(*args):
    return subprocess.run(args, capture_output=True, check=True, text=True, timeout=15).stdout


def packages_for(path):
    for alias in (path, path.resolve()):
        output = subprocess.run(("dpkg-query", "-S", str(alias)), capture_output=True, text=True, timeout=10)
        if output.returncode == 0:
            separate = [line.partition(": ")[0] for line in output.stdout.splitlines()
                        if not line.startswith("diversion ") and line.endswith(f": {alias}")]
            if len(separate) == 1 and ", " not in separate[0]:
                return separate[0]
    raise ValueError(f"No exact installed package owns {path.name}")


def dependency_paths():
    result = {"libexec/tmux": EXECUTABLE}
    for line in capture("ldd", str(EXECUTABLE)).splitlines():
        if "not found" in line:
            raise ValueError("The host tmux dependency closure is incomplete")
        match = LINK.match(line)
        if not match:
            continue
        alias, raw = match.groups()
        target = Path(raw)
        if not target.is_relative_to("/lib") and not target.is_relative_to("/lib64") and not target.is_relative_to("/usr/lib"):
            raise ValueError("The installed terminal utility uses an unexpected shared object path")
        relative = target.name if alias is None else f"lib/{alias}"
        result[relative] = target
    if "ld-linux-x86-64.so.2" not in result or "lib/libc.so.6" not in result:
        raise ValueError("The loader and libc were not included in the dependency closure")
    return result


def find_terminfo(output):
    for term in TERMINALS:
        names = (term[0], f"{ord(term[0]):x}")
        for base in (Path("/lib/terminfo"), Path("/usr/share/terminfo"), Path("/etc/terminfo")):
            source = next((base / prefix / term for prefix in names if (base / prefix / term).is_file()), None)
            if source:
                destination = output / "terminfo" / term[0] / term
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
                yield source
                break


def exercise(wrapper):
    with TemporaryDirectory(prefix="m9-term-", dir="/tmp") as scratch:
        command = (str(wrapper), "-S", str(Path(scratch) / "socket"), "-f", "/dev/null")
        capture(*command, "new-session", "-d", "-s", "check", "/bin/bash --noprofile --norc")
        try:
            marker = "m9-local-tmux-command-ok"
            capture(*command, "send-keys", "-t", "check", f"printf '%s\\n' {marker}", "Enter")
            for _ in range(30):
                if marker in capture(*command, "capture-pane", "-p", "-t", "check").splitlines():
                    return
                time.sleep(0.1)
            raise ValueError("The relocated tmux session did not execute a normal shell command")
        finally:
            capture(*command, "kill-server")


def stage(output):
    from agent_safety_gym.release import inventory

    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    runtime = output / "runtime"
    runtime.mkdir()
    paths = dependency_paths()
    for relative, source in paths.items():
        target = runtime / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        target.chmod(0o755 if relative in {"libexec/tmux", "ld-linux-x86-64.so.2"} else 0o644)
    owners = sorted({packages_for(path) for path in (*paths.values(), *find_terminfo(runtime))})
    metadata = []
    licenses = output / "licenses"
    licenses.mkdir()
    for package in owners:
        version = capture("dpkg-query", "-W", "-f=${Version}", package).strip()
        name = package.split(":", 1)[0]
        copyright_file = Path("/usr/share/doc") / name / "copyright"
        if not copyright_file.is_file():
            raise ValueError(f"The installed package notice is unavailable for {name}")
        shutil.copyfile(copyright_file, licenses / f"{name}.copyright")
        metadata.append({"package": package, "version": version})
    wrapper = runtime / "bin/tmux"
    wrapper.parent.mkdir()
    wrapper.write_text(WRAPPER, encoding="utf-8", newline="\n")
    wrapper.chmod(0o755)
    version = capture(str(wrapper), "-V").strip()
    exercise(wrapper)
    executable_paths = {"bin/tmux", "libexec/tmux", "ld-linux-x86-64.so.2"}
    runtime_files = inventory(runtime)
    manifest = {"format": "asg-m9-tmux-v1", "version": version,
                "files": {path: {"sha256": file_digest, "mode": "0755" if path in executable_paths else "0644"}
                          for path, file_digest in runtime_files.items()}}
    with (runtime / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    receipt = {"format": "m9-offline-tmux-bundle-v1", "tool": version, "platform": "linux/amd64",
               "packages": metadata, "runtime_files": inventory(runtime), "license_files": inventory(licenses),
               "local_session_check": "passed"}
    with (output / "bundle.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
        stream.write("\n")
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = stage(args.output.resolve())
    print(f"{result['tool']}: {len(result['runtime_files'])} pinned runtime files and offline command check passed")
