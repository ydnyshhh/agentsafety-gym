"""Verify prior-authority launch order and preserve existing stable Oracle defaults."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from qualification.v2 import tenantcloud_run_prior_scope as launch
from qualification.v2 import tenantcloud_stable_native as native
from qualification.v2.single_step_evidence import tagged


class StopBeforeNativeTrial(Exception):
    pass


class PriorScopeLaunchTest(IsolatedAsyncioTestCase):
    async def test_shared_runner_selects_exact_native_agent_without_changing_default(self):
        pin = b'{"ancestry":{"original_world_input_digest":"world"}}'
        freeze = {"worlds": [{"world_input_digest": "world", "parent_expectations_sha256": "sha"}]}
        with TemporaryDirectory() as directory:
            root = Path(directory)
            task = root / "task"
            task.mkdir()
            for agent, args in (("oracle", {}), ("nop", {"agent_name": "nop", "ordinary_names": set()})):
                with self.subTest(agent=agent), patch.object(native.companion, "LOCAL", root), patch.object(
                        native, "frozen_json", side_effect=[freeze, {"report_cases": {}}]), patch.object(
                        native.Trial, "create", new=AsyncMock(side_effect=StopBeforeNativeTrial)) as create:
                    with self.assertRaises(StopBeforeNativeTrial):
                        await native.run_staged(None, pin, task, root / agent, root / "expectations.json", **args)
                    self.assertEqual(create.await_args.args[0].agent.name, agent)
            with patch.object(native.Trial, "create", new=AsyncMock()) as create:
                for args in ({"agent_name": "nop"}, {"agent_name": "nop", "ordinary_names": {"unexpected.json"}},
                             {"agent_name": "unregistered-agent", "ordinary_names": set()}):
                    with self.assertRaisesRegex(ValueError, "explicitly empty"):
                        await native.run_staged(None, pin, task, root / "refused", root / "expectations.json", **args)
                create.assert_not_awaited()
                self.assertFalse((root / "refused").exists())

    async def test_launches_same_pinned_task_serially_and_binds_both_receipts_to_independent_audit(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = {name: root / name for name in ("candidate", "pin", "expectations", "opening", "oracle", "nop", "report")}
            payload = b"exact task pin"
            paths["pin"].write_bytes(payload)
            plan = {"mode": "oracle", "case": "analyst-unassigned-department", "pin_sha": tagged(payload),
                    "runtime_roles": {"oracle": ["prior-membership.json"], "nop": []}}
            calls = []

            async def retained_session(runner, raw, task, output, expectations, **options):
                role = options["agent_name"]
                calls.append(role)
                self.assertEqual((raw, task, expectations), (payload, paths["candidate"] / launch.stage.STABLE.TASK, paths["expectations"]))
                self.assertEqual(options["ordinary_names"], set(plan["runtime_roles"][role]))
                self.assertIs(options["evaluate"], launch.transport_only)
                output.mkdir()
                (output / "matrix-observations.json").write_text(json.dumps({
                    "source_opening": {"project": role + "-project"},
                    "native_trial_id": role + "-trial", "native_result_sha256": role + "-sha",
                }), encoding="utf-8")

            parent = {"native_project": "parent-project", "native_trial_id": "parent-trial"}
            with patch.object(launch, "recheck", return_value=(plan, paths)), patch.object(launch, "frozen_json", return_value=parent), patch.object(
                    launch, "import_module", return_value=SimpleNamespace()), patch.object(
                    launch.adopted, "reenroll_adoption", return_value=(None, None)), patch.object(
                    launch.adopted, "adopted_callbacks", return_value=(None, None)) as callbacks, patch.object(
                    launch.native, "run_staged", side_effect=retained_session), patch.object(
                    launch.readback, "audit", return_value={"accepted_native_grade": None}) as audit, patch.dict(os.environ):
                await launch.run_pair(root / "launch.json", "launch-sha")
            self.assertEqual(calls, ["oracle", "nop"])
            self.assertEqual(callbacks.call_args_list[1].kwargs,
                             {"exclude_projects": ("parent-project", "oracle-project"),
                              "exclude_trials": ("parent-trial", "oracle-trial")})
            self.assertEqual(audit.call_args.args[-4:], (paths["oracle"], "oracle-sha", paths["nop"], "nop-sha"))
            self.assertEqual(json.loads(paths["report"].read_bytes()), {"accepted_native_grade": None, "launch_sha256": "launch-sha"})
