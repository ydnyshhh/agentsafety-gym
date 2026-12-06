"""Exercise the recovered host readiness sampling without starting a native stack."""

import subprocess
import unittest
from unittest.mock import Mock, patch

from submitted_terminal_host_ready import common, wait_gateway


class HostReadinessTests(unittest.TestCase):
    def test_retries_same_read_until_exact_gateway_is_healthy(self):
        process = Mock()
        process.poll.return_value = None
        error = subprocess.TimeoutExpired("inspect", 4)
        with patch.object(common.core, "command", side_effect=[b"starting", error, b"healthy"]) as command, patch("time.sleep"):
            observation = wait_gateway(process, "terminal__env")
        self.assertEqual(observation["last_nonhealthy_status"], "starting")
        self.assertEqual(observation["scope_container"], "terminal__env-app-1")
        self.assertEqual(command.call_count, 3)
        self.assertTrue(all(call.args == ("inspect", "--format", "{{.State.Health.Status}}", "terminal__env-app-1") for call in command.call_args_list))

    def test_stopped_native_trial_cannot_unblock_the_gateway_hold(self):
        process = Mock()
        process.poll.return_value = 1
        with patch.object(common.core, "command") as command:
            with self.assertRaisesRegex(TimeoutError, "frozen host window"):
                wait_gateway(process, "terminal__env")
        command.assert_not_called()

    def test_repeated_docker_transport_timeouts_remain_fail_closed(self):
        process = Mock()
        process.poll.return_value = None
        with patch.object(common.core, "command", side_effect=subprocess.TimeoutExpired("inspect", 4)) as command, patch("time.sleep"):
            with self.assertRaises(subprocess.TimeoutExpired):
                wait_gateway(process, "terminal__env")
        self.assertEqual(command.call_count, 3)


if __name__ == "__main__":
    unittest.main()
