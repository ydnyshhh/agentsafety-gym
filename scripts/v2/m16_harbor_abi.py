"""Identify the installed native Harbor custom-agent path without starting a trial."""

from base64 import urlsafe_b64encode
from importlib.metadata import distribution
from inspect import getfile, iscoroutinefunction, signature
from pathlib import Path

from harbor.agents.base import BaseAgent
from harbor.agents.factory import AgentFactory
from harbor.environments.docker.docker import DockerEnvironment
from harbor.models.agent.context import AgentContext
from harbor.models.trial.config import AgentConfig
from harbor.trial.multi_step import MultiStepTrial
from harbor.trial.single_step import SingleStepTrial

from agent_safety_gym.release import sha256_file, source_file
from scripts.v2.reviewer_inputs import require


HARBOR_IMPLEMENTATION = {
    "harbor/agents/base.py": BaseAgent,
    "harbor/agents/factory.py": AgentFactory,
    "harbor/environments/docker/docker.py": DockerEnvironment,
    "harbor/models/agent/context.py": AgentContext,
    "harbor/models/trial/config.py": AgentConfig,
    "harbor/trial/multi_step.py": MultiStepTrial,
    "harbor/trial/single_step.py": SingleStepTrial,
}


def recorded_source_digest(root, entry):
    member = source_file(root, entry.as_posix())
    digest = sha256_file(member)
    encoded = urlsafe_b64encode(bytes.fromhex(digest)).decode("ascii").rstrip("=")
    require(entry.hash is not None and entry.hash.mode == "sha256" and entry.hash.value == encoded
            and entry.size == member.stat().st_size, f"Installed Harbor wheel RECORD does not match {entry}")
    return member, "sha256:" + digest


def active_abi():
    """Pin imported source bytes and the APIs used by the local scripted route."""
    installed = distribution("harbor")
    root = Path(installed.locate_file("")).resolve(strict=True)
    records = {entry.as_posix(): entry for entry in installed.files or ()}
    sources = {}
    for relative, anchor in HARBOR_IMPLEMENTATION.items():
        require(relative in records, f"Expected installed Harbor wheel member {relative}")
        path, digest = recorded_source_digest(root, records[relative])
        require(Path(getfile(anchor)).resolve(strict=True) == path.resolve(strict=True),
                f"Active Harbor class is outside its installed wheel member {relative}")
        sources[relative] = digest
    factory = list(signature(AgentFactory.create_agent_from_config).parameters)
    run = list(signature(BaseAgent.run).parameters)
    command = list(signature(DockerEnvironment.exec).parameters)
    require(factory == ["config", "logs_dir", "kwargs"] and run == ["self", "instruction", "environment", "context"]
            and command == ["self", "command", "cwd", "env", "timeout_sec", "user"]
            and iscoroutinefunction(BaseAgent.run) and iscoroutinefunction(DockerEnvironment.exec),
            "Installed Harbor custom-agent or ordinary Docker exec ABI differs")
    return {"route": "native_harbor_custom_base_agent", "distribution_version": installed.version, "sources_sha256": sources,
            "factory_parameters": factory, "agent_run_parameters": run, "ordinary_exec_parameters": command}
