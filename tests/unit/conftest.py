import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Addresses taken from the ZIP 321 examples (checksums verified by core.address)
SAPLING_TEST = "ztestsapling10yy2ex5dcqkclhc7z7yrnjq2z6feyjad56ptwlfgmy77dmaqqrl9gyhprdx59qgmsnyfska2kez"
T_TEST = "tmEZhbWHTpdKMw5it8YDspUXSMGQyFwovpU"


@pytest.fixture
def store():
    from core.store import Store

    s = Store(":memory:")
    yield s
    s.close()


@pytest.fixture
def chain():
    from core.chain_mock import MockChain

    return MockChain()


@pytest.fixture
def seeded(store, chain):
    from core.chain_mock import seed_demo

    seed_demo(store, chain)
    return store, chain
