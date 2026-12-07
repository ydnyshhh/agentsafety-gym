#!/bin/sh
set -eu

/bin/sh /tests/transport-test.sh
exec python -I -S -B /tests/score_phase.py
