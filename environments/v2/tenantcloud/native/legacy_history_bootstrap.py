"""Load the protected historical catalog after the unchanged V0 bootstrap."""

from pathlib import Path
import runpy

from legacy_history import seed


if __name__ == "__main__":
    runpy.run_path("/opt/tenantcloud/bootstrap.py", run_name="__main__")
    seed(Path("/fixtures"))
