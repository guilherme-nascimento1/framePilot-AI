import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from database import Database, RecentProjectsRepository, SettingsRepository  # noqa: E402


@pytest.fixture()
def db(tmp_path):
    d = Database(tmp_path / "test.db")
    yield d
    d.close()


@pytest.fixture()
def recents(db):
    return RecentProjectsRepository(db)


@pytest.fixture()
def settings(db):
    return SettingsRepository(db)
