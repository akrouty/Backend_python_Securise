import os
import sys, pathlib
import pytest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TEST_DB = ROOT / ".pytest_cache" / "test.db"
TEST_DB.parent.mkdir(exist_ok=True)
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"

from app.db.bootstrap import init_db
from app.db.core import engine, Base
from app.routes_apps import reset_applications
from app.security.ratelimit import reset_rate_limits

@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(bind=engine)
    init_db()
    yield
    Base.metadata.drop_all(bind=engine)

@pytest.fixture(autouse=True)
def _reset_rl_between_tests():
    reset_rate_limits()
    reset_applications()
    yield
    reset_rate_limits()
    reset_applications()
