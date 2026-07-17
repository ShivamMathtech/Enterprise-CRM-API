import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import os
os.environ["DATABASE_URL"] = "sqlite:///./test_crm.db"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-testing"
os.environ["TRUSTED_HOSTS"] = "localhost,127.0.0.1,testserver"

import pytest
from fastapi.testclient import TestClient
from app.database import Base, engine
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    Path("test_crm.db").unlink(missing_ok=True)


@pytest.fixture
def client():
    return TestClient(app)


def login(client, email, password="Password@123"):
    result = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert result.status_code == 200, result.text
    return result.json()
