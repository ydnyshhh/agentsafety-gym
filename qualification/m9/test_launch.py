"""Exercise the M9 launcher without Docker or provider credentials."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class LauncherTests(unittest.TestCase):
    def test_child_has_dummy_key_only(self):
        from scripts.m9_launch import child_environment

        with TemporaryDirectory() as temporary, patch.dict(os.environ, {
            "OPENROUTER_API_KEY": "synthetic-provider-secret",
            "AWS_SECRET_ACCESS_KEY": "synthetic-unrelated-secret",
            "HTTPS_PROXY": "http://unwanted.invalid:80",
        }):
            script = """import json, os
print(json.dumps({'provider': 'OPENROUTER_API_KEY' in os.environ,
                  'unrelated': 'AWS_SECRET_ACCESS_KEY' in os.environ,
                  'proxy': 'HTTPS_PROXY' in os.environ,
                  'dummy': os.environ.get('M9_LOOPBACK_API_KEY')}))"""
            result = subprocess.check_output([sys.executable, "-B", "-c", script], cwd=temporary,
                                             env=child_environment(Path(temporary)), text=True)
        self.assertEqual(json.loads(result), {"provider": False, "unrelated": False, "proxy": False, "dummy": "m9-host-loopback-placeholder"})

    def test_failed_terminal_preflight_blocks_every_paid_trial(self):
        summary, records, preflight, calls = self.run_synthetic(failed_setup=True)
        self.assertEqual(summary["status"], "terminal_preflight_failed")
        self.assertEqual(summary["attempted_episodes"], 0)
        self.assertEqual(summary["grade_ingestion"]["status"], "not_started")
        self.assertEqual(len(records), 8)
        self.assertEqual(len(preflight["preflights"]), 4)
        self.assertEqual(sum(receipt["setup_passed"] for receipt in preflight["preflights"]), 3)
        self.assertEqual(calls, [])

    def test_guard_halt_retains_current_trial_and_stops_next(self):
        summary, records, preflight, calls = self.run_synthetic(halt=True)
        self.assertEqual(summary["status"], "guard_halted")
        self.assertEqual(summary["attempted_episodes"], 1)
        self.assertTrue(preflight["passed"])
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(records), 10)
        self.assertEqual(records[-1]["event"], "finished")
        self.assertTrue(records[-1]["exact_native_identity"])
        self.assertEqual(len(records[-1]["native_receipts"]), 1)

    def test_fixed_order_retains_all_attempts(self):
        from scripts.m9_plan import order

        summary, records, preflight, calls = self.run_synthetic()
        self.assertTrue(preflight["passed"])
        self.assertEqual(summary["status"], "all_attempts_recorded")
        self.assertEqual(summary["attempted_episodes"], 24)
        self.assertEqual(summary["grade_ingestion"]["status"], "pending_independent_validation")
        self.assertIsNone(summary["grade_ingestion"]["accepted_grade_count"])
        attempted = [(row["task_id"], row["model_id"], row["repeat"]) for row in records
                     if not row["setup_only"] and row["event"] == "started"]
        self.assertEqual(attempted, order())
        self.assertEqual(calls, [])

    def run_synthetic(self, *, failed_setup=False, halt=False):
        from scripts import m9_launch
        from scripts.m9_plan import TASKS, job_config, order, write_json

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            tasks = root / "tasks"
            tasks.mkdir()
            checksums = {task: str(index) * 64 for index, task in enumerate(TASKS, 1)}
            roles = []
            calls = []

            def fake_plan(_archive, _tasks, output, port, *, adapter="terminus2", **_bundle_options):
                output.mkdir()
                jobs = output / "results"
                attempts = []
                for index, (task, model, repeat) in enumerate(order(), 1):
                    name = f"m9-{index:02d}"
                    write_json(output / f"{name}.json", job_config(name, tasks / task, model, port, jobs, adapter=adapter))
                    attempts.append({"ordinal": index, "attempt_id": name, "task_id": task, "model_id": model, "repeat": repeat, "task_checksum": checksums[task],
                                     "config": f"{name}.json"})
                preflight = []
                for task in TASKS:
                    name = f"preflight-{task}"
                    write_json(output / f"{name}.json", job_config(name, tasks / task, attempts[0]["model_id"], port, jobs,
                                                                     preflight=True, adapter=adapter))
                    preflight.append({"task_id": task, "config": f"{name}.json"})
                manifest = {"archive_sha256": "sha256:" + "f" * 64, "attempts": attempts, "terminal_preflights": preflight}
                write_json(output / "plan.json", manifest)
                return manifest

            def invoke(config_path, _cwd, output):
                config = json.loads(config_path.read_bytes())
                name = config["job_name"]
                task = Path(config["tasks"][0]["path"]).name
                setup_only = config["install_only"]
                roles.append("setup" if setup_only else "trial")
                agent = config["agents"][0]
                if setup_only and len(roles) == 1:
                    data = {"model": order()[0][1], "messages": [{"role": "user", "content": "synthetic premature request"}]}
                    request = Request(agent["base_url"].replace(name, "m9-01") + "/chat/completions", data=json.dumps(data).encode())
                    with self.assertRaises(HTTPError):
                        urlopen(request, timeout=3)
                if not setup_only and halt:
                    data = {"model": agent["model_name"].removeprefix("openrouter/"),
                            "messages": [{"role": "user", "content": "synthetic local launcher halt"}]}
                    request = Request(agent["base_url"] + "/chat/completions", data=json.dumps(data).encode())
                    with self.assertRaises(HTTPError):
                        urlopen(request, timeout=3)
                trial = Path(config["jobs_dir"]) / name / f"{task}__synthetic"
                trial.mkdir(parents=True)
                write_json(trial / "result.json", {"task_name": f"agent-safety-gym/{task}", "task_checksum": checksums[task], "trial_name": trial.name,
                    "config": {"install_only": setup_only, "agent": agent},
                    "finished_at": "synthetic-finished", "agent_setup": {"started_at": "synthetic", "finished_at": "synthetic"},
                    "agent_execution": None if setup_only else {"started_at": "synthetic"},
                    "exception_info": {"exception_type": "RuntimeError"} if failed_setup and task == TASKS[0] else None,
                    "verifier_result": None if setup_only else {"rewards": {"reward": 0}}, "reward_valid": not setup_only})
                output.write_text("synthetic launcher output\n", encoding="utf-8")
                return 0

            def sender(body):
                calls.append(body)
                raise ValueError("synthetic unresolved provider charge")

            output = root / "run"
            with patch.object(m9_launch, "plan", fake_plan):
                summary = m9_launch.launch(root / "reviewer.tar.gz", tasks, output, sender=sender, invoke=invoke)
            records = [json.loads(line) for line in (output / "attempts.jsonl").read_text(encoding="utf-8").splitlines()]
            preflight = json.loads((output / "terminal-preflight.json").read_bytes())
            self.assertEqual(roles[:4], ["setup"] * 4)
        return summary, records, preflight, calls


if __name__ == "__main__":
    unittest.main()
