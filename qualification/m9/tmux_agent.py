"""Run stock Terminus2 terminal semantics with a pinned, offline tmux bundle."""

from pathlib import Path
from secrets import token_hex
import shlex
from tempfile import TemporaryDirectory

from harbor.agents.terminus_2.terminus_2 import Terminus2Options
from harbor.models.trial.paths import EnvironmentPaths

from qualification.m9.host_agent import M9Terminus2, PreinstalledTmuxSession
from qualification.m9.tmux_bundle import MANIFEST, VERSION, verify_bundle


class BundledTerminalOptions(Terminus2Options):
    m9_tmux_bundle: Path | None = None
    m9_tmux_manifest_sha256: str | None = None


class TerminalPath:
    """Apply the tool PATH to stock terminal-control commands only."""

    def __init__(self, environment, directory):
        self.environment = environment
        self.directory = directory

    def __getattr__(self, name):
        return getattr(self.environment, name)

    async def exec(self, command, **kwargs):
        prefix = f'export PATH={shlex.quote(self.directory + "/bin")}:"$PATH"; '
        return await self.environment.exec(prefix + command, **kwargs)


async def stage_terminal(environment, directory, digest):
    target = "/tmp/asg-m9-tmux-" + token_hex(8)
    quoted = shlex.quote(target)
    with TemporaryDirectory(prefix="m9-tmux-verified-") as temporary:
        verified = Path(temporary)
        bundle = verify_bundle(directory, digest, copy_to=verified)
        create = await environment.exec(f"umask 022; mkdir -m 0755 -- {quoted}", user="root", timeout_sec=10)
        if create.return_code != 0:
            raise RuntimeError("Could not create the disposable M9 terminal-tool directory")
        await environment.upload_dir(source_dir=verified, target_dir=target)

    hashes = "".join(f"{entry['sha256']}  {name}\n" for name, entry in sorted(bundle["files"].items())) + f"{digest}  {MANIFEST}\n"
    executable = [name for name, entry in bundle["files"].items() if entry["mode"] == "0755"]
    regular = [MANIFEST, *(name for name, entry in bundle["files"].items() if entry["mode"] == "0644")]
    checks = (f"cd {quoted} && printf %s {shlex.quote(hashes)} | sha256sum --check --strict --status"
              f" && chown -R 0:0 -- {quoted} && find {quoted} -type d -exec chmod 0755 {{}} +"
              " && " + shlex.join(["chmod", "0444", "--", *regular]) + " && " + shlex.join(["chmod", "0555", "--", *executable]))
    copied = await environment.exec(checks, user="root", timeout_sec=20)
    if copied.return_code != 0:
        raise RuntimeError("The disposable task container did not verify the pinned tmux bytes and permissions")
    wrapped = TerminalPath(environment, target)
    ready = await wrapped.exec("command -v bash >/dev/null && tmux -V", user=environment.default_user, timeout_sec=10)
    if ready.return_code != 0 or VERSION not in (ready.stdout or "").splitlines():
        raise RuntimeError("The pinned tmux bundle or bash is unavailable to the task's ordinary agent user")
    return wrapped


class M9BundledTerminus2(M9Terminus2):
    options_model = BundledTerminalOptions

    @staticmethod
    def name():
        return "m9-bundled-terminus-2"

    def __init__(self, logs_dir, model_name=None, *, m9_tmux_bundle=None, m9_tmux_manifest_sha256=None, **kwargs):
        if not m9_tmux_bundle or not m9_tmux_manifest_sha256:
            raise ValueError("M9 bundled Terminus2 requires the host tmux directory and manifest digest")
        self._bundle_dir = Path(m9_tmux_bundle)
        self._bundle_digest = m9_tmux_manifest_sha256
        super().__init__(logs_dir, model_name, **kwargs)

    async def setup(self, environment):
        terminal_environment = await stage_terminal(environment, self._bundle_dir, self._bundle_digest)
        self._session = PreinstalledTmuxSession(
            session_name=self.name(), environment=terminal_environment, logging_path=EnvironmentPaths.agent_dir / "terminus_2.pane",
            local_asciinema_recording_path=None, remote_asciinema_recording_path=None,
            pane_width=self.options.tmux_pane_width, pane_height=self.options.tmux_pane_height, user=environment.default_user,
        )
        await self._session.start()
