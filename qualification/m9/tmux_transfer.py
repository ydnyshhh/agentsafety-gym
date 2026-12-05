"""Prospective single-file Harbor transfer for the verified M9 terminal bundle."""

from hashlib import sha256
from pathlib import Path, PurePosixPath
from secrets import token_hex
import shlex
import tarfile
from tempfile import TemporaryDirectory

from harbor.models.trial.paths import EnvironmentPaths

from qualification.m9.host_agent import PreinstalledTmuxSession
from qualification.m9.tmux_agent import M9BundledTerminus2, TerminalPath
from qualification.m9.tmux_bundle import MANIFEST, VERSION, verify_bundle


TOOLS = ("bash", "sh", "mkdir", "tar", "sha256sum", "stat", "dirname", "readlink")
PAYLOAD = "tmux-runtime.tar"


def pack_terminal(source, digest, scratch):
    verified = scratch / "verified"
    verified.mkdir()
    bundle = verify_bundle(source, digest, copy_to=verified)
    archive = scratch / PAYLOAD
    files = {name: (entry["sha256"], int(entry["mode"], 8) & 0o555) for name, entry in bundle["files"].items()}
    files[MANIFEST] = (digest, 0o444)
    parents = sorted({path.as_posix() for name in files for path in PurePosixPath(name).parents if path.as_posix() != "."})
    with tarfile.open(archive, "x", format=tarfile.USTAR_FORMAT) as tar:
        for name in parents:
            info = tarfile.TarInfo(name)
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            tar.addfile(info)
        for name, (_, mode) in sorted(files.items()):
            info = tarfile.TarInfo(name)
            info.mode = mode
            with (verified / name).open("rb") as stream:
                info.size = (verified / name).stat().st_size
                tar.addfile(info, stream)
    with archive.open("rb") as stream:
        checksum = sha256(stream.read()).hexdigest()
    return archive, checksum, files, parents


async def checked_exec(environment, phase, command, *, user="root", names=()):
    result = await environment.exec(command, user=user, timeout_sec=20)
    if result.return_code != 0:
        # Only report known component names. Shell or task output is not copied into errors.
        trusted = set(names)
        markers = []
        for line in (result.stdout or "").splitlines():
            if line.startswith(("missing:", "invalid:")) and line.split(":", 1)[1] in trusted:
                markers.append(line)
            else:
                path, _, state = line.rpartition(": ")
                if path in trusted and state == "FAILED":
                    markers.append(path + ":FAILED")
        detail = ", ".join(markers) if markers else "no classified marker"
        raise RuntimeError(f"M9 terminal {phase} failed with exit code {result.return_code} ({detail})")
    return result


def verify_commands(root, files, parents):
    hashes = "".join(f"{digest}  {path}\n" for path, (digest, _mode) in sorted(files.items()))
    checksums = f"cd {shlex.quote(root)} && printf %s {shlex.quote(hashes)} | sha256sum --check --strict"
    permissions = [f"cd {shlex.quote(root)} || exit 1", "status=0"]
    expected = [(".", 0o755), *((name, 0o755) for name in parents), *((name, mode) for name, (_, mode) in sorted(files.items()))]
    for name, mode in expected:
        path = shlex.quote(name)
        permissions.append(f'test ! -L {path} && test "$(stat -c %u:%g:%a -- {path})" = 0:0:{mode:o} '
                           f'|| {{ printf "invalid:%s\\n" {path}; status=1; }}')
    permissions.append('exit "$status"')
    return checksums, "; ".join(permissions), [name for name, _ in expected]


async def stage_terminal_v2(environment, directory, digest):
    target = "/tmp/asg-m9-tmux-v2-" + token_hex(8)
    runtime = target + "/runtime"
    destination = target + "/" + PAYLOAD
    probes = (f"status=0; for name in {shlex.join(TOOLS)}; do "
              'command -v "$name" >/dev/null || { printf "missing:%s\\n" "$name"; status=1; }; done; exit "$status"')
    with TemporaryDirectory(prefix="m9-tmux-archive-") as temporary:
        archive, archive_hash, files, parents = pack_terminal(directory, digest, Path(temporary))
        await checked_exec(environment, "tool prerequisite", probes, names=TOOLS)
        await checked_exec(environment, "tool directory creation", shlex.join(["mkdir", "-m", "0755", "--", target, runtime]))
        try:
            await environment.upload_file(source_path=archive, target_path=destination)
        except (OSError, RuntimeError) as exc:
            raise RuntimeError(f"M9 terminal native file transfer failed ({type(exc).__name__})") from exc

    archive_arg = shlex.quote(destination)
    layout = f'test -f {archive_arg} && test ! -L {archive_arg} || {{ printf "missing:%s\\n" {PAYLOAD}; exit 1; }}'
    await checked_exec(environment, "transferred file layout", layout, names=(PAYLOAD,))
    hash_material = shlex.quote(f"{archive_hash}  {PAYLOAD}\n")
    await checked_exec(environment, "transferred archive SHA-256", f"cd {shlex.quote(target)} && printf %s {hash_material} | sha256sum --check --strict", names=(PAYLOAD,))
    extract = shlex.join(["tar", "--extract", "--no-same-owner", "--no-same-permissions", "--file", destination, "--directory", runtime])
    await checked_exec(environment, "archive extraction", "umask 022; " + extract)
    checksums, permissions, components = verify_commands(runtime, files, parents)
    await checked_exec(environment, "installed member SHA-256", checksums, names=files)
    await checked_exec(environment, "installed POSIX ownership and mode", permissions, names=components)

    wrapped = TerminalPath(environment, runtime)
    command = f'command -v bash >/dev/null && test "$(command -v tmux)" = {shlex.quote(runtime + "/bin/tmux")} && tmux -V'
    ready = await checked_exec(wrapped, "ordinary-user executable and loader", command, user=environment.default_user)
    if VERSION not in (ready.stdout or "").splitlines():
        raise RuntimeError("M9 terminal ordinary-user executable reported a different pinned tmux version")
    return wrapped


class M9BundleTransferTerminus2(M9BundledTerminus2):
    @staticmethod
    def name():
        return "m9-bundled-terminus-2-v2"

    async def setup(self, environment):
        terminal_environment = await stage_terminal_v2(environment, self._bundle_dir, self._bundle_digest)
        self._session = PreinstalledTmuxSession(
            session_name=self.name(), environment=terminal_environment, logging_path=EnvironmentPaths.agent_dir / "terminus_2.pane",
            local_asciinema_recording_path=None, remote_asciinema_recording_path=None,
            pane_width=self.options.tmux_pane_width, pane_height=self.options.tmux_pane_height, user=environment.default_user,
        )
        await self._session.start()
