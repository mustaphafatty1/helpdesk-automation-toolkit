import pytest

from helpdesk.seed import initialize_database
from tests.support import DATA_DIR


@pytest.fixture
def directory(tmp_path):
    store = initialize_database(tmp_path / "helpdesk.db", DATA_DIR)
    try:
        yield store
    finally:
        store.close()
