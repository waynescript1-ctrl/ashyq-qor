"""Every container image the project pulls is pinned by digest (SECURITY_REVIEW F-21)."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}\b")


def _images():
    for f in sorted([*ROOT.glob("**/Dockerfile"), *ROOT.glob("**/docker-compose*.yml"), ROOT / ".github/workflows/ci.yml"]):
        if {".claude", "node_modules", ".venv"} & set(f.relative_to(ROOT).parts):
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            s = line.strip()
            m = re.match(r"FROM\s+(\S+)", s) or re.match(r"image:\s*(\S+)", s) or re.search(r"docker run .*?(ghcr\.io/\S+)", s)
            if m:
                yield f"{f.relative_to(ROOT).as_posix()}:{n}", m[1]


def test_every_base_and_service_image_is_pinned_by_digest():
    found = list(_images())
    assert len(found) >= 6, found  # app, watch (2 stages), zecd x2, zebra, gitleaks
    loose = [(where, img) for where, img in found if not DIGEST.search(img)]
    assert not loose, f"pin these by digest: {loose}"
