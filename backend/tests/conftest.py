import os

os.environ.setdefault("DATABASE_URL", "postgresql://postgres@localhost:55432/vie_test")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)
