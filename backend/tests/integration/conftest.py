import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import SCHEMA
from app.core.security import PASSWORDS
from app.db.models import Base, User
from app.db.session import engine, get_db
from app.main import app


@pytest.fixture(scope="module", autouse=True)
def database_schema():
    if os.environ.get("RUN_DB_TESTS") != "1":
        pytest.skip("RUN_DB_TESTS=1 enables isolated RDS integration tests")
    assert SCHEMA.startswith("linlin_test_")
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
        Base.metadata.create_all(connection)
    yield
    with engine.begin() as connection:
        connection.execute(text(f'DROP SCHEMA "{SCHEMA}" CASCADE'))


@pytest.fixture
def db():
    with Session(engine, expire_on_commit=False) as session:
        yield session
        session.rollback()
    assert SCHEMA.startswith("linlin_test_")
    with engine.begin() as connection:
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())


@pytest.fixture
def client(db):
    def override():
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise

    app.dependency_overrides[get_db] = override
    with TestClient(app, base_url="https://testserver") as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def admin(client, db):
    user = User(
        username="manager", display_name="测试主管", role="supervisor", password_hash=PASSWORDS.hash("TestOnly123")
    )
    db.add(user)
    db.flush()
    response = client.post("/api/v1/auth/login", json={"username": "manager", "password": "TestOnly123"})
    assert response.status_code == 200
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return user
