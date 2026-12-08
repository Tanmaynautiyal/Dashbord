import secrets
from contextlib import contextmanager

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import main
from app.core.security import hash_password
from app.dependencies.database import get_db
from app.models.notification import UserNotificationState
from app.models.user import User

FEED = "/api/notifications"
FIRST_ADDRESS = "first@example.com"
SECOND_ADDRESS = "second@example.com"


def add_accounts(database):
    passwords = {email: secrets.token_urlsafe(24) for email in (FIRST_ADDRESS, SECOND_ADDRESS)}
    with database() as db:
        for email, password in passwords.items():
            db.add(User(name=email.split("@")[0], email=email, password_hash=hash_password(password)))
        db.commit()
    return passwords


def sign_in(client, email, passwords):
    response = client.post("/api/auth/login", json={"email": email, "password": passwords[email]})
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def feed(client, headers, **params):
    response = client.get(FEED, headers=headers, params=params)
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "private, no-store"
    return {item["id"]: item for item in response.json()}


@contextmanager
def running_app(database):
    app = main.create_app()

    def session():
        with database() as db:
            yield db

    app.dependency_overrides[get_db] = session
    with TestClient(app) as client:
        yield client


def test_notifications_require_authentication(api_client):
    assert api_client.get(FEED).status_code == 401
    assert api_client.post(f"{FEED}/mark-all-read").status_code == 401
    assert api_client.post(f"{FEED}/notif-1/toggle-read").status_code == 401
    assert api_client.delete(f"{FEED}/notif-1").status_code == 401


def test_notification_state_is_isolated_and_survives_app_restart(database):
    passwords = add_accounts(database)
    with running_app(database) as client:
        first = sign_in(client, FIRST_ADDRESS, passwords)
        second = sign_in(client, SECOND_ADDRESS, passwords)

        baseline = feed(client, second)
        assert feed(client, first) == baseline
        assert baseline["notif-1"]["unread"] is True
        assert baseline["notif-4"]["unread"] is False

        # A supplied user selector has no effect on the account used by the mutation.
        with database() as db:
            other_id = db.scalar(select(User.id).where(User.email == SECOND_ADDRESS))
        response = client.post(f"{FEED}/notif-1/toggle-read", headers=first,
                               params={"user_id": str(other_id)}, json={"user_id": str(other_id)})
        assert response.status_code == 200
        assert feed(client, first)["notif-1"]["unread"] is False
        assert feed(client, second) == baseline

        assert client.post(f"{FEED}/mark-all-read", headers=first).status_code == 200
        assert client.post(f"{FEED}/notif-4/toggle-read", headers=first).status_code == 200
        assert set(feed(client, first, category="tech_trend", unread_only=True)) == {"notif-4"}
        for _ in range(2):
            assert client.delete(f"{FEED}/notif-3", headers=first).status_code == 200
        assert client.post(f"{FEED}/notif-3/toggle-read", headers=first).status_code == 404
        first_feed = feed(client, first)
        assert "notif-3" not in first_feed
        assert feed(client, second) == baseline

    with running_app(database) as client:
        assert feed(client, first) == first_feed
        assert feed(client, second) == baseline
        assert client.post(f"{FEED}/notif-3/toggle-read", headers=second).status_code == 200
        assert feed(client, second)["notif-3"]["unread"] is False
        assert "notif-3" not in feed(client, first)


def test_unknown_notifications_do_not_create_state(api_client, database):
    passwords = add_accounts(database)
    first = sign_in(api_client, FIRST_ADDRESS, passwords)
    assert api_client.post(f"{FEED}/unknown/toggle-read", headers=first).status_code == 404
    assert api_client.delete(f"{FEED}/unknown", headers=first).status_code == 200
    with database() as db:
        assert db.scalar(select(UserNotificationState.notification_id)) is None
