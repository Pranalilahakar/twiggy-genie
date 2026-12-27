import os
from urllib.parse import unquote, urlsplit

import pytest
from fastapi.testclient import TestClient

database_url = os.environ.get("DATABASE_URL", "").strip()
database_name = unquote(urlsplit(database_url).path.rsplit("/", 1)[-1])
if database_name != "twiggy_genie_test_db":
    raise RuntimeError(
        "Backend tests require DATABASE_URL to target twiggy_genie_test_db."
    )

from app.database import Base, engine
from app import models

Base.metadata.create_all(bind=engine)

from app.main import app


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client
