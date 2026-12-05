"""Entry point for the staged reference roles and pinned transport wire layer."""

import sys

sys.path[:0] = ["/opt/ledgerflow/runtime", "/opt/ledgerflow/wheels-site"]

import roles
from reference_routes import dispatch


if __name__ == "__main__":
    roles.dispatch = dispatch
    roles.serve(sys.argv[1])
