"""Start one installed first-party runtime role."""

import sys

sys.path[:0] = ["/opt/ledgerflow/runtime", "/opt/ledgerflow/wheels-site"]
from roles import serve


if __name__ == "__main__":
    serve(sys.argv[1])
