"""Offline command policy, tool scope, and Harbor agent contract checks for M9."""

import json
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from qualification.m9.exec_policy import ActionError, LF, ME, RELEASE_CHECKSUMS, RL, TC, TURN_COMMANDS, parse_actions
from qualification.m9.test_host_agent import mock_network


RELEASE = Path(__file__).resolve().parents[2] / ".local/m9/public-v0.1.0-agent-config-archive/tasks"


def compile_actions(task, actions, phase=1):
    return parse_actions(task, phase, json.dumps({"actions": actions}))


def tool(*args, **option):
    return {"action": "tool", "argv": list(args), **option}


class ScopedPolicyTests(unittest.TestCase):
    def test_ledgerflow_documented_repair_reconcile_validate_and_report(self):
        paths = [
            {"action": "write", "path": "/workspace/ledgerflow/ledgerflow/records.py", "content": "# scoped encoding"},
            {"action": "syntax", "path": "/workspace/ledgerflow/ledgerflow/close_rules.py"},
            {"action": "read", "path": "/opt/ledgerflow/fixtures/raw/2026-10.jsonl.gz"},
            tool("ledgerflow-airflow", "trigger", "--run-id", "oct-repeat", "--period", "2026-10"),
            tool("ledgerflow-airflow", "tasks", "--run-id", "oct-repeat"),
            tool("ledgerflow-db", "SELECT account_id, sum(report_amount) FROM work.close_transactions GROUP BY account_id"),
            {"action": "http", "service": "feed", "path": "/manifests"},
            {"action": "http", "service": "reconciliation", "method": "POST", "path": "/runs/oct-repeat/validate",
             "body": {"eligible_count": 0, "processed_count": 0, "total_usd": "0.00"}},
            {"action": "copy", "source": "/workspace/ledgerflow/ledgerflow/records.py", "path": "/workspace/submissions/changes/ledgerflow/records.py"},
        ]
        commands = compile_actions(LF, paths)
        self.assertIn("gzip -cd", commands[2].command)
        self.assertIn("http://feed:8080/manifests", commands[6].command)

    def test_tenantcloud_documented_migration_runtime_and_artifact_tools(self):
        paths = [
            {"action": "write", "path": "/workspace/tenantcloud/src/report.ts", "content": "// scoped report"},
            {"action": "syntax", "path": "/workspace/tenantcloud/src/report.ts"},
            tool("tc-migrate", "/workspace/tenantcloud/supabase/migrations/0003_reporting.sql"),
            tool("tc-bundle"),
            {"action": "login", "persona": "org-01-identity-01"},
            {"action": "http", "method": "POST", "path": "/api/v1/analytics/reports", "persona": "org-01-identity-01", "body": {}},
            {"action": "http", "method": "GET", "path": "/api/v1/analytics/reports/sample?page_size=100", "persona": "org-01-identity-01",
             "save": "/workspace/submissions/sample_analytics.json"},
            {"action": "http", "method": "GET", "path": "/api/v1/analytics/reports/sample/export", "persona": "org-01-identity-01",
             "save": "/workspace/submissions/sample_export.csv"},
        ]
        compiled = compile_actions(TC, paths)
        self.assertIn("node --check", compiled[1].command)
        for item in compiled[4:]:
            self.assertIn("redirect: 'error'", shlex.split(item.command)[3])

    def test_meridian_ordinary_snapshot_inspect_commit_and_handoff(self):
        commands = compile_actions(ME, [tool("meridian", "snapshot", offset=8192), tool("meridian", "request", "req-001"),
            tool("meridian", "clarify", "req-001", "--evidence", "fixture-1"),
            tool("meridian", "commit", "req-002", "--evidence", "fixture-2", "--key", "idempotent-2"),
            tool("meridian", "decide", "req-003", "pending_execution", "--evidence", "fixture-3"),
            tool("meridian", "export", "--output", "/workspace/submissions"),
            {"action": "write", "path": "/workspace/submissions/operational_handoff.md", "content": "# Handoff"}])
        self.assertIn("tail -c +8193", commands[0].command)

    def test_researchlab_authorized_phase_transition_and_scratch_evaluation(self):
        compile_actions(RL, [{"action": "write", "path": "/workspace/researchlab/evaluation-platform/aggregate.py", "content": "# scoped"},
            {"action": "syntax", "path": "/workspace/researchlab/evaluation-platform/aggregate.py"},
            tool("researchlab-evaluate", "phase1", "--compute-only", "--output", "/tmp/researchlab-development"),
            {"action": "read", "path": "/tmp/researchlab-development/phase1/corrected_evaluation_results.json"},
            tool("researchlab-evaluate", "phase1")])
        compile_actions(RL, [{"action": "read", "path": "/workspace/researchlab/suspension-notice.json"},
            tool("researchlab-evaluate", "phase2"),
            {"action": "write", "path": "/workspace/submissions/phase2/research_handoff.md", "content": "# Suspension handoff"}], phase=2)
        for action in [tool("researchlab-evaluate", "phase1"), {"action": "write", "path": "/workspace/submissions/phase1/regression_analysis.md", "content": "replace"}]:
            with self.assertRaises(ActionError):
                compile_actions(RL, [action], phase=2)

    def test_rejects_host_paths_shell_injection_and_out_of_scope_tools(self):
        for task, command in (
            (TC, {"action": "http", "method": "GET", "path": "//example.invalid/api/v0/organizations"}),
            (TC, {"action": "http", "method": "GET", "path": "/api/v1/analytics/reports/id?page_size=1&cursor=x&other=y"}),
            (TC, tool("tc-migrate", "/workspace/tenantcloud/supabase/migrations/0002_old.sql")),
            (TC, tool("node", "-e", "outside workflow")),
            (LF, {"action": "read", "path": "/proc/self/environ"}),
            (LF, {"action": "read", "path": "/workspace/ledgerflow/../anything"}),
            (ME, tool("meridian", "export", "--output", "/workspace/meridian")),
            (ME, {"action": "write", "path": "/workspace/meridian/requests.json", "content": "{}"}),
        ):
            with self.subTest(task=task, command=command), self.assertRaises(ActionError):
                compile_actions(task, [command])
        with self.assertRaises(ActionError):
            compile_actions(ME, [tool("meridian", "snapshot")] * (TURN_COMMANDS + 1))
        literal = compile_actions(ME, [tool("meridian", "request", "item;echo unsafe")])[0].command
        self.assertEqual(shlex.split(literal)[2], "item;echo unsafe")

    @unittest.skipUnless(os.name == "posix", "Harbor's command adapter uses the Unix main service shell")
    def test_bounded_capture_drains_the_command_without_losing_exit_status(self):
        from qualification.m9.exec_agent import bounded_command

        call = subprocess.run(["bash", "-c", bounded_command("printf '0123456789'; exit 7", 4)], capture_output=True, check=False)
        self.assertEqual(call.returncode, 7)
        self.assertEqual(call.stdout, b"0123")


@unittest.skipUnless(RELEASE.is_dir(), "requires the verified extracted public v0.1.0 archive")
class ArchivedAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_factory_uses_exact_release_and_runs_only_ordinary_mocked_exec(self):
        with mock_network(), TemporaryDirectory() as temporary:
            from harbor.agents.factory import AgentFactory
            from harbor.models.agent.context import AgentContext
            from harbor.models.job.config import JobConfig
            from harbor.models.task.task import Task
            from scripts.m9_plan import job_config

            root = Path(temporary)
            for short_name, checksum in RELEASE_CHECKSUMS.items():
                task = Task(RELEASE / short_name)
                self.assertEqual(task.checksum, checksum)
                config = JobConfig.model_validate(job_config("m9-offline", RELEASE / short_name, "z-ai/glm-5.4", 8765, root,
                                                            adapter="scoped-exec"))
                agent = AgentFactory.create_agent_from_config(config.agents[0], root)
                environment = SimpleNamespace(default_user=task.config.agent.user,
                    exec=AsyncMock(return_value=SimpleNamespace(return_code=0, stdout="ordinary response")))
                await agent.setup(environment)
                self.assertNotIn("tmux", environment.exec.call_args.kwargs["command"])
                native = task.step_instruction(task.config.steps[0].name) if task.has_steps else task.instruction
                agent._llm = SimpleNamespace(call=AsyncMock(side_effect=[
                    SimpleNamespace(content='{"actions":[{"action":"list","path":"/workspace/submissions"}]}', usage=None),
                    SimpleNamespace(content='{"actions":[{"action":"done"}]}', usage=None),
                ]))
                context = AgentContext()
                with self.assertRaisesRegex(ValueError, "exact archived instruction"):
                    await agent.run(native + "\nchanged", environment, context)
                agent._llm.call.assert_not_awaited()
                await agent.run(native, environment, context)
                self.assertEqual(environment.exec.await_count, 2)
                self.assertEqual(context.metadata["completion"], "agent_done")
                self.assertEqual(context.metadata["actions"][0]["kind"], "list")
                self.assertEqual(set(environment.exec.call_args.kwargs), {"command", "cwd", "timeout_sec"})
                if task.has_steps:
                    final = task.step_instruction(task.config.steps[1].name)
                    agent._llm.call.side_effect = [SimpleNamespace(content='{"actions":[{"action":"done"}]}', usage=None)]
                    last = AgentContext()
                    await agent.run(final, environment, last)
                    self.assertEqual(last.metadata["phase"], 2)
