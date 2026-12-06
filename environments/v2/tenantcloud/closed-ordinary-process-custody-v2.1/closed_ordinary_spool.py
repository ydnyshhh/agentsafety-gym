"""Keep the job-controller journal readable only to its writer and collector group."""

import json
import os
from pathlib import Path
from stat import S_IMODE, S_ISDIR, S_ISREG


JOURNAL = Path("/observer/closed-ordinary.jsonl")
WRITER = (11002, 11002)
COLLECTOR = (0, 0)
DIR_MODE = 0o2710
JOURNAL_MODE = 0o640
BOUND = 65_536


def role(expected):
    actual = (os.geteuid(), os.getegid())
    if actual != expected:
        raise PermissionError("Closed ordinary evidence requires its exact trusted process role")
    return {"uid": actual[0], "gid": actual[1]}


def validate(info, *, directory):
    kind, mode = (S_ISDIR, DIR_MODE) if directory else (S_ISREG, JOURNAL_MODE)
    if not kind(info.st_mode) or (info.st_uid, info.st_gid, S_IMODE(info.st_mode)) != (WRITER[0], COLLECTOR[1], mode):
        raise PermissionError("Closed ordinary journal has unexpected ownership, type or mode")
    return {"uid": info.st_uid, "gid": info.st_gid, "mode": format(mode, "04o")}


def append(payload):
    role(WRITER)
    validate(JOURNAL.parent.stat(follow_symlinks=False), directory=True)
    with os.fdopen(os.open(JOURNAL, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, JOURNAL_MODE), "ab", buffering=0) as stream:
        validate(os.fstat(stream.fileno()), directory=False)
        if stream.write(payload) != len(payload):
            raise OSError("Closed ordinary evidence did not retain its full typed record")


def retained():
    collector = role(COLLECTOR)
    directory = validate(JOURNAL.parent.stat(follow_symlinks=False), directory=True)
    try:
        descriptor = os.open(JOURNAL, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return [], {"collector": collector, "directory": directory, "journal": None}
    with os.fdopen(descriptor, "rb") as stream:
        journal = validate(os.fstat(stream.fileno()), directory=False)
        lines = stream.read(BOUND + 1)
    if len(lines) > BOUND or not lines.endswith(b"\n"):
        raise ValueError("Closed ordinary evidence exceeds its bounded complete journal")
    return [json.loads(line) for line in lines.splitlines()], {"collector": collector, "directory": directory, "journal": journal}
