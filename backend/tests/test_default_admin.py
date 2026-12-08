import secrets

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import main
from app.core.security import verify_password
from app.database.seed import bootstrap_admin, rotate_admin_password
from app.dependencies.database import get_db
from app.models.user import User, UserRole


def test_bootstrap_preserves_existing_admin_and_rejects_non_admin(database):
    password = secrets.token_urlsafe(24)
    with database() as db:
        assert bootstrap_admin(db, "Operator@example.com", password)
        admin = db.scalar(select(User).where(User.email == "operator@example.com"))
        first_hash = admin.password_hash
        admin.is_active = False
        db.add(User(name="Regular User", email="regular@example.com", password_hash=first_hash, role=UserRole.USER))
        db.commit()
        assert not bootstrap_admin(db, "OPERATOR@example.com", secrets.token_urlsafe(24))
        assert admin.password_hash == first_hash
        assert admin.is_active is False
        assert verify_password(password, first_hash)
        with pytest.raises(ValueError, match="non-admin"):
            bootstrap_admin(db, "regular@example.com", secrets.token_urlsafe(24))
        assert db.scalar(select(User.role).where(User.email == "regular@example.com")) == UserRole.USER


def test_startup_preserves_password_and_rotation_invalidates_sessions(database):
    email = "operator@example.com"
    original = secrets.token_urlsafe(24)
    rotated = secrets.token_urlsafe(24)
    with TestClient(main.create_app()) as client:
        assert client.get("/health").status_code == 200
    with database() as db:
        assert db.scalar(select(User.id)) is None
        bootstrap_admin(db, email, original)

    def new_app():
        app = main.create_app()

        def session():
            with database() as db:
                yield db

        app.dependency_overrides[get_db] = session
        return app

    with TestClient(new_app()) as client:
        login = client.post("/api/auth/login", json={"email": email, "password": original})
        assert login.status_code == 200
        auth = {"Authorization": "Bearer " + login.json()["access_token"]}
        assert client.get("/api/admin/test", headers=auth).status_code == 200
    with database() as db:
        with pytest.raises(ValueError, match="different"):
            rotate_admin_password(db, email, original)
        rotate_admin_password(db, email, rotated)
    with TestClient(new_app()) as client:
        assert client.get("/api/auth/me", headers=auth).status_code == 401
        assert client.post("/api/auth/login", json={"email": email, "password": original}).status_code == 401
        assert client.post("/api/auth/login", json={"email": email, "password": rotated}).status_code == 200
