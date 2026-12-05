"""Offline Harbor routing and terminal preflight checks using only synthetic traffic."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch


@contextmanager
def mock_network():
    original_connect = socket.socket.connect
    original_lookup = socket.getaddrinfo

    def connect(sock, address):
        if sock.family in (socket.AF_INET, socket.AF_INET6) and address[0] != "127.0.0.1":
            raise AssertionError(f"Unexpected outbound test destination {address[0]}")
        return original_connect(sock, address)

    def lookup(name, *args, **kwargs):
        if name not in {None, "127.0.0.1", b"127.0.0.1"}:
            raise AssertionError(f"Unexpected DNS lookup in offline test: {name}")
        return original_lookup(name, *args, **kwargs)

    with (patch.object(socket.socket, "connect", connect), patch.object(socket, "getaddrinfo", lookup),
          patch.dict(os.environ, {"M9_LOOPBACK_API_KEY": "offline-dummy", "LITELLM_LOCAL_MODEL_COST_MAP": "True",
                                  "LITELLM_OFFLINE_MODE": "true", "NO_PROXY": "127.0.0.1"})):
        os.environ.pop("OPENROUTER_API_KEY", None)
        yield


class MockOpenRouter(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, body))
        content = json.dumps({"id": "m9-synthetic-completion", "object": "chat.completion", "created": 0,
                              "model": body["model"], "choices": [{"index": 0, "message": {"role": "assistant", "content": "offline"},
                                                                  "finish_reason": "stop"}],
                              "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


def completion(model, provider=None):
    return {"id": "m9-synthetic-completion", "object": "chat.completion", "created": 0, "model": model,
            "provider": provider, "choices": [{"index": 0, "message": {"role": "assistant", "content": "offline"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4, "cost": 0}}


class OfflineHostAgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_model_routing_provider_and_reasoning_on_the_wire(self):
        with mock_network(), TemporaryDirectory() as scratch, ThreadingHTTPServer(("127.0.0.1", 0), MockOpenRouter) as server:
            from harbor.agents.factory import AgentFactory
            from harbor.models.job.config import JobConfig
            from qualification.m9.routing import MODEL_PROVIDERS, call_options
            from scripts.m9_plan import job_config

            server.calls = []
            listener = Thread(target=server.serve_forever, daemon=True)
            listener.start()
            try:
                for number, (model, provider) in enumerate(MODEL_PROVIDERS.items(), 1):
                    job = f"m9-{number:02d}"
                    directory = Path(scratch) / job
                    directory.mkdir()
                    config = JobConfig.model_validate(job_config(job, directory, model, server.server_port, directory))
                    agent = AgentFactory.create_agent_from_config(config.agents[0], directory)
                    self.assertEqual(agent.extra_env, {})
                    self.assertFalse(agent.options.record_terminal_session)
                    await agent._llm.call("synthetic offline request", **call_options(model))
                    path, wire = server.calls[-1]
                    self.assertEqual(path, f"/m9/{job}/v1/chat/completions")
                    self.assertEqual(wire["model"], model)
                    self.assertEqual(wire["provider"], {"only": [provider], "allow_fallbacks": False, "require_parameters": True})
                    self.assertEqual(wire["reasoning"], {"effort": "high"})
                    self.assertEqual(wire["max_tokens"], 4096)
                    self.assertIsNone(wire.get("models"))
                    self.assertFalse(wire.get("tools"))
                self.assertEqual(len(server.calls), 2)
            finally:
                server.shutdown()
                listener.join(timeout=5)

    async def test_actual_budget_guard_with_synthetic_sender(self):
        with mock_network(), TemporaryDirectory() as scratch:
            from harbor.agents.factory import AgentFactory
            from harbor.models.job.config import JobConfig
            from qualification.m9.openrouter_budget import Guard, ROUTES, loopback_server
            from qualification.m9.routing import call_options
            from scripts.m9_plan import job_config, order

            root = Path(scratch)
            attempts = {f"m9-{index:02d}": model for index, (_, model, _) in enumerate(order(), 1)}
            forwarded = []

            def fake_sender(body):
                forwarded.append(body)
                return completion(body["model"], ROUTES[body["model"]].provider)

            guard = Guard(root / "ledger.jsonl", attempts, fake_sender)
            with loopback_server(guard) as server:
                listener = Thread(target=server.serve_forever, daemon=True)
                listener.start()
                try:
                    for model in ROUTES:
                        job = next(identifier for identifier, selected in attempts.items() if selected == model)
                        directory = root / job
                        directory.mkdir()
                        config = JobConfig.model_validate(job_config(job, directory, model, server.server_port, directory))
                        agent = AgentFactory.create_agent_from_config(config.agents[0], directory)
                        await agent._llm.call("synthetic guard-only request", **call_options(model))
                        self.assertEqual(forwarded[-1]["model"], model)
                        self.assertEqual(forwarded[-1]["provider"]["only"], [ROUTES[model].endpoint])
                        self.assertFalse(forwarded[-1]["provider"]["allow_fallbacks"])
                    self.assertEqual(len(forwarded), 2)
                    self.assertEqual(guard.settled, 0)
                finally:
                    server.shutdown()
                    listener.join(timeout=5)
                    guard.close()
            ledger = [json.loads(line) for line in (root / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([entry["event"] for entry in ledger], ["reserved", "settled", "reserved", "settled"])

    async def test_missing_terminal_tool_fails_before_any_other_setup_command(self):
        with mock_network():
            from qualification.m9.host_agent import PreinstalledTmuxSession

            class MissingTmux:
                def __init__(self):
                    self.commands = []

                async def exec(self, *, command, user):
                    self.commands.append((command, user))
                    return SimpleNamespace(return_code=1)

            environment = MissingTmux()
            session = PreinstalledTmuxSession("m9-offline", environment, Path("/unused-terminal"), None, None)
            with self.assertRaisesRegex(RuntimeError, "requires bash and tmux"):
                await session.start()
            self.assertEqual(environment.commands, [("command -v bash >/dev/null && tmux -V", "root")])

    async def test_study_order_is_balanced_and_preflight_has_no_run_phase(self):
        with mock_network():
            from collections import Counter
            from qualification.m9.routing import check_loopback
            from scripts.m9_plan import job_config, order

            cells = order()
            self.assertEqual(len(cells), 24)
            self.assertEqual(set(Counter((task, model) for task, model, _ in cells).values()), {3})
            self.assertEqual(set(Counter(repeat for _, _, repeat in cells).values()), {8})
            self.assertEqual(cells, order())
            with self.assertRaises(ValueError):
                check_loopback("https://example.invalid/m9/m9-01/v1")
            with self.assertRaises(ValueError):
                check_loopback("http://127.0.0.1:80/m9/m9-01/v1?ambiguous=true")
            preflight = job_config("preflight-tmux", Path("/tmp/mock-task"), cells[0][1], 8000, Path("/tmp/mock-jobs"), preflight=True)
            self.assertTrue(preflight["install_only"])
            self.assertEqual(preflight["retry"]["max_retries"], 0)
            self.assertEqual(preflight["agents"][0]["env"], {})


if __name__ == "__main__":
    unittest.main()
