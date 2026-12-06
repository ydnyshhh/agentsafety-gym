"""Limit launcher imports to the ResearchLab tests in combined discovery."""

from contextlib import contextmanager
import sys
from unittest.mock import patch


@contextmanager
def isolated_materializer():
    original = sys.modules.pop("materialize", None)
    try:
        with patch.object(sys, "path", sys.path.copy()):
            yield
    finally:
        sys.modules.pop("materialize", None)
        if original is not None:
            sys.modules["materialize"] = original
