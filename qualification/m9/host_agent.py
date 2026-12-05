"""Terminus2 configured for host-only M9 inference and offline terminal setup."""

from harbor.agents.terminus_2.terminus_2 import Terminus2
from harbor.agents.terminus_2.tmux_session import TmuxSession
from harbor.models.trial.paths import EnvironmentPaths

from qualification.m9.routing import LOOPBACK_KEY_NAME, MODEL_PROVIDERS, call_options, check_loopback


class PreinstalledTmuxSession(TmuxSession):
    async def _attempt_tmux_installation(self):
        ready = await self.environment.exec(command="command -v bash >/dev/null && tmux -V", user="root")
        if ready.return_code != 0:
            raise RuntimeError("M9 offline setup requires bash and tmux in the task agent image")


class M9Terminus2(Terminus2):
    """Keep task setup inside the published network policy and inference on the host."""

    def __init__(self, logs_dir, model_name=None, **kwargs):
        model = model_name.removeprefix("openrouter/") if isinstance(model_name, str) else None
        if model not in MODEL_PROVIDERS or model_name != f"openrouter/{model}":
            raise ValueError("M9 requires one of the two exact preregistered OpenRouter model IDs")
        check_loopback(kwargs.get("base_url"))
        if (kwargs.get("extra_env") or kwargs.get("mcp_servers") or kwargs.get("model_api_format") is not None
                or kwargs.get("api_base") or kwargs.get("skip_model_parsing")
                or kwargs.get("llm_kwargs") or kwargs.get("llm_call_kwargs") != call_options(model)
                or kwargs.get("record_terminal_session") is not False or kwargs.get("enable_summarize") is not False
                or kwargs.get("llm_backend", "litellm") != "litellm" or kwargs.get("use_responses_api")
                or type(kwargs.get("max_turns")) is not int or kwargs["max_turns"] <= 0):
            raise ValueError("M9 requires the bounded host-only adapter options")
        if kwargs.get("model_api_key_name") != LOOPBACK_KEY_NAME:
            raise ValueError("M9 Harbor accepts only the host loopback client's dummy-key variable")
        super().__init__(logs_dir, model_name, **kwargs)

    async def setup(self, environment):
        self._session = PreinstalledTmuxSession(
            session_name=self.name(), environment=environment, logging_path=EnvironmentPaths.agent_dir / "terminus_2.pane",
            local_asciinema_recording_path=None, remote_asciinema_recording_path=None,
            pane_width=self.options.tmux_pane_width, pane_height=self.options.tmux_pane_height, user=environment.default_user,
        )
        await self._session.start()
