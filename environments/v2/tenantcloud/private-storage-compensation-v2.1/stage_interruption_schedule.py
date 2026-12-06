"""Connect the pre-publication hold only on a new exact compensation fixture."""

import ast
from pathlib import Path
from shutil import copyfile

from stage_prepared_upload import replace


HERE = Path(__file__).resolve().parent
MODULE = "interruption_schedule.py"


def install(task):
    trusted = task / "environment/trusted"
    queue, dockerfile = (trusted / name for name in ("private_completion_queue.py", "Dockerfile"))
    anchor = "    confirmed = prepare_for_completion(db, response, actor, fresh_actor)\n"
    updated = replace(queue.read_text(encoding="utf-8"), anchor, anchor +
                      "    from interruption_schedule import hold_after_upload\n    hold_after_upload(db, response, confirmed)\n")
    ast.parse(updated, filename=queue.name)
    copyfile(HERE / MODULE, trusted / MODULE)
    queue.write_text(updated, encoding="utf-8", newline="\n")
    with dockerfile.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"COPY {MODULE} /usr/local/lib/python3.12/site-packages/\n")
