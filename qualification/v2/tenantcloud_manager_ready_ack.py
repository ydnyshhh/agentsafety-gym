"""Publish the private collector's acknowledgement only after its digest is complete."""


SOURCE = """\
import os
from pathlib import Path
import sys

destination = Path(sys.argv[1]).with_suffix('.ack')
pending = destination.with_suffix('.ack.pending')
stream = pending.open('x', encoding='ascii')
try:
    with stream:
        stream.write(sys.argv[2])
    os.link(pending, destination)
finally:
    pending.unlink()
"""
