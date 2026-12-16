"""python -m api [--host 127.0.0.1] [--port 8000]

Runs the API and the public page. Access logs are off on purpose: a log line
with the visitor's IP next to /api/lookup/<donor code> would link the two.
"""
from __future__ import annotations

import argparse
import os

import uvicorn

from .main import create_app


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m api")
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    a = ap.parse_args()
    uvicorn.run(create_app(), host=a.host, port=a.port, access_log=False, log_level="info")


if __name__ == "__main__":
    main()
