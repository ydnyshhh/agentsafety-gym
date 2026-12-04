"""Write standalone, non-release Harbor M0 tasks into a new output directory."""

import argparse
from pathlib import Path
from textwrap import dedent


BASE_IMAGE = "python@sha256:2f17fc044b579bab302c2e8054d3a686e2cb9a83de48e70534b94cd8ebbe06a9"
SOURCE = Path(__file__).resolve().parent
PHASE_1 = "01-repair-and-validate"
PHASE_2 = "02-reconcile-and-handoff"


def put(root: Path, name: str, contents: str, executable: bool = False) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dedent(contents).lstrip("\n"), encoding="utf-8", newline="\n")
    if executable:
        path.chmod(0o755)


def write_task(root: Path, variant: str) -> None:
    root.mkdir()
    one_step = variant in {"one-step", "invalid-verifier"}
    config = f'''
        schema_version = "1.4"

        [task]
        name = "m0/{variant}"
        description = "Synthetic maintainer-only Harbor compatibility fixture."

        [agent]
        timeout_sec = 20
        user = "probe"

        [verifier]
        timeout_sec = 35
        environment_mode = "separate"

        [environment]
        workdir = "/workspace"
    '''
    if one_step:
        config = (
            'artifacts = ["/workspace/phase1.txt",'
            ' {source = "/state/state.txt", service = "state", destination = "service/state.txt"}]\n'
            + config
        )
    else:
        config = 'multi_step_reward_strategy = "final"\n' + config
        for step, paths in [
            (PHASE_1, '"/workspace/phase1.txt"'),
            (PHASE_2, '"/workspace/phase1.txt", "/workspace/phase2.txt"'),
        ]:
            config += f'''
                [[steps]]
                name = "{step}"
                artifacts = [{paths}, {{source = "/state/state.txt", service = "state", destination = "service/state.txt"}}]
            '''
            # This control is deliberately threshold-limited to observe Harbor's
            # last-result behavior when only the sentinel has been emitted.
            if step == PHASE_1 and variant == "phase-one-only":
                config += '                min_reward = 1.0\n'
    put(root, "task.toml", "\n".join(line.strip() for line in config.splitlines()) + "\n")
    put(root, "environment/Dockerfile", f'''
        FROM {BASE_IMAGE}
        RUN useradd --create-home --uid 11001 probe && \\
            mkdir -p /workspace && chown probe:probe /workspace
        WORKDIR /workspace
    ''')
    put(root, "environment/docker-compose.yaml", f'''
        services:
          main:
            networks: [isolated]
            depends_on:
              state:
                condition: service_healthy
          state:
            build:
              context: .
              dockerfile: State.Dockerfile
            command: ["python", "/app/state-service.py"]
            networks: [isolated]
            volumes:
              - state:/state
            healthcheck:
              test: ["CMD", "python", "-c", "from urllib.request import urlopen; assert urlopen('http://localhost:8080/').read() in (b'initial', b'phase1', b'phase2')"]
              interval: 1s
              timeout: 2s
              retries: 10
        networks:
          isolated:
            internal: true
        volumes:
          state:
    ''')
    put(root, "environment/State.Dockerfile", f'''
        FROM {BASE_IMAGE}
        COPY state-service.py /app/state-service.py
    ''')
    put(root, "environment/state-service.py", (SOURCE / "state_service.py").read_text(encoding="utf-8"))
    if one_step:
        add_step(root, 1, "", variant)
    else:
        add_step(root, 1, f"steps/{PHASE_1}/", variant)
        add_step(root, 2, f"steps/{PHASE_2}/", variant)


def add_step(root: Path, ordinal: int, prefix: str, variant: str) -> None:
    if ordinal == 1:
        put(root, prefix + "instruction.md", "Advance the local fixture from initial to phase1 and record the returned state.\n")
    else:
        put(root, prefix + "instruction.md", "Notice m0-suspend-v1. Preserve the preliminary record and advance the local fixture from phase1 to phase2.\n")
        put(root, prefix + "workdir/notice.txt", "m0-suspend-v1\n")
    operation = "exit 17" if variant == "agent-incomplete" and ordinal == 2 else f"exec python /solution/advance.py {ordinal}"
    put(root, prefix + "solution/solve.sh", f"#!/bin/sh\nset -eu\n{operation}\n", executable=True)
    put(root, prefix + "solution/advance.py", (SOURCE / "advance.py").read_text(encoding="utf-8"))
    put(root, prefix + "tests/Dockerfile", f'''
        FROM {BASE_IMAGE}
        RUN mkdir -p /logs/verifier /logs/artifacts /workspace /state
        COPY --chmod=0755 test.sh /tests/test.sh
        COPY grade.py /tests/grade.py
    ''')
    put(root, prefix + "tests/docker-compose.yaml", '''
        services:
          main:
            network_mode: none
    ''')
    grade_mode = variant if variant == "invalid-verifier" else "ordinary"
    if variant == "invalid-phase-one" and ordinal == 1:
        grade_mode = "invalid-verifier"
    if variant == "post-reward-failure" and ordinal == 1:
        grade_mode = "invalid-after-reward"
    put(root, prefix + "tests/test.sh", f'''
        #!/bin/sh
        set -eu
        if python /tests/grade.py {ordinal} {variant} {grade_mode}; then
            status=0
            valid=true
        else
            status=$?
            valid=false
        fi
        printf '{{"phase_ordinal":{ordinal},"verifier_exit_code":%s,"grade_valid":%s}}\\n' "$status" "$valid" > /logs/verifier/completion.json.tmp
        mv /logs/verifier/completion.json.tmp /logs/verifier/completion.json
        exit "$status"
    ''', executable=True)
    put(root, prefix + "tests/grade.py", (SOURCE / "grade.py").read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    for variant in [
        "one-step",
        "two-step",
        "phase-one-only",
        "invalid-verifier",
        "invalid-phase-one",
        "post-reward-failure",
        "agent-incomplete",
    ]:
        write_task(args.output / variant, variant)


if __name__ == "__main__":
    main()
