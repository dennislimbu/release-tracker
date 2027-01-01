import os
import tempfile

# Set before the app is imported. The pipeline supplies a real PostgreSQL here.
os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/test.db")
os.environ["API_KEY"] = "test-key"
os.environ["TEAM_LEAD_PASSWORD"] = "test-password"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


@pytest.fixture
def visitor():
    """Someone who has not signed in."""
    Base.metadata.drop_all(engine)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def client(visitor):
    """The first team lead, signed in."""
    details = {"username": "teamlead", "password": "test-password"}
    assert visitor.post("/api/login", json=details).status_code == 204
    return visitor
