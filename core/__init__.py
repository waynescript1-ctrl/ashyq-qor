import warnings

# Starlette 1.x asks for the `httpx2` package for its TestClient; the pinned, pip-audited httpx works
# the same. The snapshot, bench and in-process audit use TestClient, so keep their output clean.
warnings.filterwarnings("ignore", message=r"Using `httpx` with `starlette\.testclient` is deprecated")
