"""Exercise the real installed Harbor factory without calling a model or starting Docker."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from harbor.agents.factory import AgentFactory
from harbor.agents.nop import NopAgent
from harbor.models.trial.config import AgentConfig

from qualification.m7_scripted_agent import LedgerFlowAgent
from scripts.v2.m16_harbor_abi import HARBOR_IMPLEMENTATION, active_abi


CUSTOM = "qualification.m7_scripted_agent:LedgerFlowAgent"


class InstalledHarborABITests(TestCase):
    def test_active_sources_match_wheel_and_custom_factory_accepts_provider_free_config(self):
        receipt = active_abi()
        self.assertEqual(receipt["distribution_version"], "0.28.0")
        self.assertEqual(set(receipt["sources_sha256"]), set(HARBOR_IMPLEMENTATION))
        self.assertEqual(receipt["ordinary_exec_parameters"], ["self", "command", "cwd", "env", "timeout_sec", "user"])
        config = AgentConfig(import_path=CUSTOM, override_timeout_sec=5)
        self.assertIs(AgentFactory.get_agent_class_from_config(config), LedgerFlowAgent)
        with TemporaryDirectory() as directory:
            agent = AgentFactory.create_agent_from_config(config, Path(directory))
            self.assertIs(type(agent), LedgerFlowAgent)
            self.assertEqual((agent.name(), agent.version()), ("agentsafety-m7-ledgerflow", "1.0.0"))
        self.assertIsNone(config.model_name)
        self.assertIsNone(config.base_url)
        self.assertFalse(config.resume_trajectory)

    def test_actual_harbor_prefers_builtin_name_over_populated_custom_path(self):
        config = AgentConfig(name="nop", import_path=CUSTOM)
        self.assertIs(AgentFactory.get_agent_class_from_config(config), NopAgent)
