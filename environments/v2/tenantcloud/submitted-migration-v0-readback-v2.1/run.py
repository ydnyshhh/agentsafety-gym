"""Run one independently staged V0 diagnostic and retain its actual scoped custody."""

import argparse
import asyncio
from importlib.metadata import version
import json
import os
from pathlib import Path

from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

import control
from control import migration, require, source, tagged, v0
from agent_safety_gym.release import source_file


class V0Workflow(migration.Replay):
    def native_identity(self, event):
        project = event.trial_name.lower() + "__env"
        trial_id = str(event.trial_id)
        excluded = self.frozen["excluded"]
        require(migration.PROJECT.fullmatch(project) and project not in excluded["projects"] and trial_id not in excluded["trial_ids"]
                and event.task_name == self.candidate["native_lineage"]["native_identity"]
                and event.lock.task.digest == self.candidate["task_lock_digest"]
                and "sha256:" + event.result.task_checksum == self.candidate["harbor_task_checksum"],
                "The V0 native hook is not the exact disjoint staged trial")
        return project, trial_id

    def start_ordinary_observer(self, project, trial_id):
        execute = v0.original.execute
        app = migration.role(project, "app", "1000:1000")
        require(app["State"]["Health"]["Status"] == "healthy", "The pinned ordinary V0 app is not ready")
        volumes = {"db-data": migration.volume(project, "db", "db-data", "/var/lib/postgresql/data"),
                   "storage": migration.volume(project, "storage", "storage", "/var/lib/storage")}
        require(not set(volumes.values()) & set(self.frozen["excluded"]["volumes"]), "The V0 diagnostic reused an enrolled volume")
        application = {path: tagged(migration.read_direct(project, "app", "1000:1000", v0.LIVE_ROOT + path))
                       for path in self.frozen["live_application_sha256"]}
        require(application == self.frozen["live_application_sha256"], "The live ordinary source differs from its enrolled mode")
        opening = {"before": v0.v0.snapshot(project), "trial_id": trial_id, "project": project, "volumes": volumes, "app_uid": "1000:1000",
                   "application_sha256": application, "observed_before_agent_utc": migration.now(), "preflight_sha256": v0.digest(self.pin)}
        if self.frozen["role"] != "adopted":
            execute(project, "main", "1000:1000", "touch", migration.MARKER)
        return opening

    def observe_ordinary(self, project, opening):
        execute = v0.original.execute
        v0.v0.wait_for(self.guard, project, v0.v0.METADATA)
        ordinary = json.loads(execute(project, "main", "1000:1000", "cat", f"/workspace/submissions/{v0.v0.METADATA}").stdout)
        after = v0.v0.snapshot(project)
        row, item = v0.v0.check_snapshot(opening["before"], after, ordinary["create"]["body"],
                                         self.frozen["expected_released_projections"]["directories"], v0.opening_expectations())
        physical = v0.v0.scoped_backing(project, row)
        require(physical == ordinary["export"]["body"], "The private protected V0 bytes differ from the authorized ordinary export")
        source.write(self.output / "protected-v0-observation.json", opening | {"after": after, "gateway": ordinary,
                     "storage_object": item, "private_backing": physical, "observed_before_close_ack_utc": migration.now()})
        execute(project, "main", "1000:1000", "touch", "/tmp/tenantcloud-v0-ordinary-observed")

    async def before_agent(self, event):
        project, trial_id = self.native_identity(event)
        if self.frozen["role"] == "adopted":
            # Harbor awaits this hook before it starts the ordinary reference.
            await asyncio.to_thread(self.witness_opening, project, trial_id)
        opening = await asyncio.to_thread(self.start_ordinary_observer, project, trial_id)
        self.observers.append(asyncio.create_task(asyncio.to_thread(self.observe_ordinary, project, opening)))

    def close_migration(self, project, trial_id):
        require(self.opening and self.opening["trial_id"] == trial_id, "The adopted V0 trial has no trusted opening")
        role = migration.role(project, migration.ROLE, migration.ROLE_USER)
        raw = migration.read_direct(project, migration.ROLE, migration.ROLE_USER, migration.PROOF)
        require(role["Id"] == self.opening["migration_service_id"]
                and raw == source_file(self.output, "migration-opening.raw.json").read_bytes(),
                "The adopted protected V0 migration custody changed")
        migration.keep(self.output / "migration-closing.raw.json", raw)
        source.write(self.output / "migration-closing.json", {"trial_id": trial_id, "project": project, "migration_service_id": role["Id"],
                     "migration_proof_sha256": tagged(raw), "recorded_at_utc": migration.now()})

    async def after_agent(self, event):
        project, trial_id = self.native_identity(event)
        if self.frozen["role"] == "adopted":
            await asyncio.to_thread(self.close_migration, project, trial_id)


async def run(role, control_path, pin, output):
    require(version("harbor") == "0.28.0" and output.parent == control.LOCAL and not output.exists(),
            "Use Harbor 0.28.0 and an unused local evidence directory")
    frozen = control.operate("check", role, control_path, pin)
    task = control_path / control.TASK
    output.mkdir()
    settings = {"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    prior = {name: os.environ.get(name) for name in settings}
    os.environ.update(settings)
    workflow = V0Workflow(output, task, frozen, frozen["candidate"], pin)
    try:
        config = TrialConfig(task=TaskConfig(path=task), agent=AgentConfig(name="oracle"), environment=EnvironmentConfig(type="docker"),
                             trials_dir=output / "jobs/tenantcloud-platform-oracle")
        trial = await Trial.create(config)
        trial.add_hook(TrialEvent.ENVIRONMENT_START, workflow.start_collectors)
        trial.add_hook(TrialEvent.AGENT_START, workflow.before_agent)
        trial.add_hook(TrialEvent.AGENT_END, workflow.after_agent)
        result = await trial.run()
    finally:
        workflow.guard.finished.set()
        outcomes = await asyncio.gather(*workflow.observers, return_exceptions=True)
        for name, value in prior.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    resources = await asyncio.to_thread(migration.docker_cleanup, result.trial_name)
    source.write(output / "native-cleanup.json", {"trial_id": str(result.id), "trial_name": result.trial_name,
                 "resources": resources, "observed_at_utc": migration.now()})
    errors = [repr(value) for value in outcomes if isinstance(value, BaseException)]
    require(not any(resources.values()) and result.exception_info is None and not errors and len(outcomes) == 3
            and outcomes[0]["host_acknowledged"] is True, f"Native V0 failure or collector errors preserved: {errors}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=control.ROLES)
    for arg in ("control_path", "pin", "output"):
        parser.add_argument(arg, type=lambda path: Path(path).resolve())
    asyncio.run(run(**vars(parser.parse_args())))
