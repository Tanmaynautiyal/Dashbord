import os
import sys
from pathlib import Path

# Use an isolated configuration even when the developer has a real .env.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["APP_ENV"] = "development"
for key in ("DATABASE_URL", "JWT_SECRET_KEY", "RESEND_API_KEY", "EMAIL_FROM", "CORS_ALLOWED_ORIGINS",
            "RENDER", "RENDER_TRUST_EDGE_IP", "VERCEL_ENV", "ACCESS_TOKEN_EXPIRE_MINUTES"):
    os.environ.pop(key, None)

from app.core import config

config.Settings.model_config["env_file"] = None

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.database.base import Base
from app.dependencies.database import get_db


@pytest.fixture
def database(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'auth.db'}")
    factory = sessionmaker(bind=engine, autoflush=False)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(main, "engine", engine)
    monkeypatch.setattr(main, "SessionLocal", factory)
    yield factory
    engine.dispose()


@pytest.fixture
def api_client(database):
    app = main.create_app()

    def session():
        with database() as db:
            yield db

    app.dependency_overrides[get_db] = session
    with TestClient(app) as client:
        yield client
