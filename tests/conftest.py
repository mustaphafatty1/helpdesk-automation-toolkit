from datetime import datetime, timezone
from pathlib import Path

import pytest

from helpdesk.seed import initialize_database

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
NOW = datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
def directory(tmp_path):
    store = initialize_database(tmp_path / "helpdesk.db", DATA_DIR)
    try:
        yield store
    finally:
        store.close()
