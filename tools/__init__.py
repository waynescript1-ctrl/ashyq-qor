"""Project commands that work the same on Windows, macOS and Linux: python -m tools <command>."""

import warnings

# Starlette 1.x asks for the `httpx2` package for its TestClient; the pinned, pip-audited httpx works
# the same (see core/__init__.py). snapshot, bench and quickstart import TestClient before core.
warnings.filterwarnings("ignore", message=r"Using `httpx` with `starlette\.testclient` is deprecated")
