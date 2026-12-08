import json
import secrets
from datetime import datetime, timedelta, timezone

import httpx
import jwt
import pytest
from sqlalchemy import select, update

from app.api import auth
from app.core.config import get_settings
from app.core.security import auth_digest, hash_password
from app.models.activity_log import ActivityLog
from app.models.otp import AuthRateLimit, EmailOTP
from app.models.user import User, UserRole
from app.services import email_service


EMAIL = "member@example.com"


@pytest.fixture
def email_enabled(monkeypatch):
    monkeypatch.setattr(auth, "is_email_configured", lambda: True)


@pytest.fixture
def mailbox(monkeypatch, email_enabled):
    deliveries = []
    monkeypatch.setattr(auth, "send_otp_email", lambda *args: deliveries.append(args))
    return deliveries


def signup(client, password, route="/api/auth/register-otp"):
    return client.post(route, json={"name": "Example Member", "email": EMAIL, "password": password, "role": "admin"})


def verify(client, code):
    return client.post("/api/auth/verify-registration-otp", json={"email": EMAIL, "otp": code})


def bearer(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_registration_requires_otp_and_cannot_grant_admin(api_client, database, mailbox):
    password = secrets.token_urlsafe(18)
    response = signup(api_client, password, "/api/auth/register")
    assert response.status_code == 202
    address, code, purpose = mailbox.pop()
    assert (address, purpose) == (EMAIL, "registration")
    assert len(code) == 6 and code.isdecimal()
    assert code not in response.text and password not in response.text
    with database() as db:
        assert db.scalar(select(User.id)) is None
        record = db.scalar(select(EmailOTP))
        assert len(record.code_digest) == 64 and code not in record.code_digest
        assert password not in record.payload_data
    assert api_client.post("/api/auth/login", json={"email": EMAIL, "password": password}).status_code == 401
    assert signup(api_client, password).status_code == 429
    verified = verify(api_client, code)
    assert verified.status_code == 200
    assert verified.json()["user"]["role"] == "user"
    assert verified.headers["Cache-Control"] == "no-store"
    assert verify(api_client, code).status_code == 400
    assert api_client.get("/api/admin/test", headers=bearer(verified)).status_code == 403
    assert api_client.post("/api/settings/email/test", headers=bearer(verified)).status_code == 403
    with database() as db:
        assert db.scalar(select(EmailOTP.payload_data)) is None


@pytest.mark.parametrize("expired", [False, True])
def test_otp_expiration_and_attempt_limit(api_client, database, mailbox, expired):
    assert signup(api_client, secrets.token_urlsafe(18)).status_code == 200
    code = mailbox[0][1]
    if expired:
        with database() as db:
            db.execute(update(EmailOTP).values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
            db.commit()
    else:
        wrong_code = "000000" if code != "000000" else "111111"
        for _ in range(5):
            assert verify(api_client, wrong_code).status_code == 400
        with database() as db:
            record = db.scalar(select(EmailOTP))
            assert record.attempts == 5
            assert record.is_used and record.payload_data is None
    assert verify(api_client, code).status_code == 400


def test_registration_cannot_sign_into_account_created_while_otp_pending(api_client, database, mailbox):
    assert signup(api_client, secrets.token_urlsafe(18)).status_code == 200
    with database() as db:
        db.add(User(name="Provisioned Admin", email=EMAIL,
                    password_hash=hash_password(secrets.token_urlsafe(18)), role=UserRole.ADMIN))
        db.commit()
    assert verify(api_client, mailbox[0][1]).status_code == 409
    assert verify(api_client, mailbox[0][1]).status_code == 400


def test_recovery_changes_password_once_and_revokes_old_token(api_client, database, mailbox):
    password = secrets.token_urlsafe(18)
    new_password = secrets.token_urlsafe(18)
    with database() as db:
        db.add(User(name="Example Member", email=EMAIL, password_hash=hash_password(password)))
        db.commit()
    login = api_client.post("/api/auth/login", json={"email": EMAIL, "password": password})
    assert api_client.get("/api/auth/me", headers=bearer(login)).status_code == 200
    forgot = api_client.post("/api/auth/forgot-password", json={"email": EMAIL})
    assert forgot.status_code == 200
    code = mailbox[0][1]
    assert code not in forgot.text
    payload = {"email": EMAIL, "otp": code, "new_password": new_password}
    assert api_client.post("/api/auth/reset-password", json=payload).status_code == 200
    assert api_client.post("/api/auth/reset-password", json=payload).status_code == 400
    assert api_client.get("/api/auth/me", headers=bearer(login)).status_code == 401
    assert api_client.post("/api/auth/login", json={"email": EMAIL, "password": password}).status_code == 401
    login = api_client.post("/api/auth/login", json={"email": EMAIL, "password": new_password})
    assert login.status_code == 200
    changed = api_client.post("/api/auth/change-password", json={
        "current_password": new_password, "new_password": secrets.token_urlsafe(18),
    }, headers=bearer(login))
    assert changed.status_code == 200
    assert api_client.get("/api/auth/me", headers=bearer(login)).status_code == 401
    assert api_client.get("/api/auth/me", headers=bearer(changed)).status_code == 200


def test_failed_delivery_leaves_no_valid_otp(api_client, database, monkeypatch, caplog, email_enabled):
    sent_codes = []

    def reject(email, code, purpose):
        sent_codes.append(code)
        raise email_service.EmailDeliveryError("private provider response")

    monkeypatch.setattr(auth, "send_otp_email", reject)
    response = signup(api_client, secrets.token_urlsafe(18))
    assert response.status_code == 503
    assert "private provider response" not in response.text
    assert verify(api_client, sent_codes[-1]).status_code == 400
    with database() as db:
        assert db.scalar(select(EmailOTP.id)) is None
        db.add(User(name="Example Member", email=EMAIL, password_hash=hash_password(secrets.token_urlsafe(18))))
        db.execute(update(AuthRateLimit).values(expires_at=datetime.now(timezone.utc) - timedelta(seconds=1)))
        db.commit()
    known = api_client.post("/api/auth/forgot-password", json={"email": EMAIL})
    unknown = api_client.post("/api/auth/forgot-password", json={"email": "other@example.com"})
    assert known.status_code == unknown.status_code == 200
    assert known.json()["message"] == unknown.json()["message"]
    assert sent_codes[-1] not in known.text and sent_codes[-1] not in caplog.text
    with database() as db:
        assert db.scalar(select(EmailOTP.id)) is None


def test_jwt_requires_expiration_and_validation_errors_hide_input(api_client):
    key = get_settings().jwt_secret_key.get_secret_value()
    now = datetime.now(timezone.utc)
    for claims in ({}, {"exp": now - timedelta(seconds=1)}):
        token = jwt.encode({"sub": "invalid", "iat": now, "session": "a" * 64, **claims}, key, algorithm="HS256")
        assert api_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    marker = "private-invalid-field"
    response = api_client.post("/api/auth/login", json={"email": marker, "password": ""})
    assert response.status_code == 422 and marker not in response.text


@pytest.mark.parametrize("outcome", ["accepted", "timeout", "rejected"])
def test_resend_http_contract_and_safe_failures(monkeypatch, caplog, outcome):
    monkeypatch.setenv("RESEND_API_KEY", "re_" + secrets.token_urlsafe(20))
    monkeypatch.setenv("EMAIL_FROM", "accounts@example.com")
    get_settings.cache_clear()
    real_client = httpx.Client
    code = "058392"

    def send(request):
        assert str(request.url) == "https://api.resend.com/emails"
        assert request.headers["Authorization"] == "Bearer " + get_settings().resend_api_key.get_secret_value()
        body = json.loads(request.content)
        assert body["from"] == "Dev Productivity <accounts@example.com>"
        assert body["to"] == [EMAIL]
        assert code in body["text"]
        if outcome == "timeout":
            raise httpx.ReadTimeout("provider secret", request=request)
        status = 200 if outcome == "accepted" else 429
        return httpx.Response(status, json={"detail": "provider secret"})

    monkeypatch.setattr(email_service.httpx, "Client", lambda **kwargs: real_client(
        transport=httpx.MockTransport(send), **kwargs
    ))
    try:
        if outcome == "accepted":
            email_service.send_otp_email(EMAIL, code, "registration")
        else:
            with pytest.raises(email_service.EmailDeliveryError, match="unavailable"):
                email_service.send_otp_email(EMAIL, code, "registration")
            assert "provider secret" not in caplog.text and code not in caplog.text
    finally:
        get_settings.cache_clear()


def test_concurrent_registration_consumes_the_code_only_once(api_client, mailbox):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    assert signup(api_client, secrets.token_urlsafe(18)).status_code == 200
    code = mailbox[0][1]
    barrier = Barrier(2)

    def submit():
        barrier.wait(timeout=5)
        return verify(api_client, code).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: submit(), range(2)))
    assert sorted(results) == [200, 400]


@pytest.mark.parametrize("email_env", [{}, {"EMAIL_FROM": "accounts@example.com"}])
def test_no_email_disables_registration_and_recovery(api_client, database, monkeypatch, email_env):
    for variable, value in email_env.items():
        monkeypatch.setenv(variable, value)
    get_settings.cache_clear()

    def reject_send(*args):
        pytest.fail("Disabled email authentication attempted to send a code.")

    monkeypatch.setattr(auth, "send_otp_email", reject_send)
    password = secrets.token_urlsafe(20)
    try:
        assert api_client.get("/api/auth/email-status").json()["configured"] is False
        assert signup(api_client, password).status_code == 503
        assert signup(api_client, password, "/api/auth/register").status_code == 503
        assert verify(api_client, "123456").status_code == 503
        assert api_client.post("/api/auth/forgot-password", json={"email": EMAIL}).status_code == 503
        assert api_client.post("/api/auth/reset-password", json={
            "email": EMAIL, "otp": "123456", "new_password": password,
        }).status_code == 503
        with database() as db:
            for model in (User, EmailOTP, AuthRateLimit):
                assert db.scalar(select(model)) is None
    finally:
        get_settings.cache_clear()


def test_issued_codes_cannot_be_redeemed_after_email_is_disabled(api_client, database, mailbox, monkeypatch):
    password = secrets.token_urlsafe(20)
    assert signup(api_client, password).status_code == 200
    signup_code = mailbox.pop()[1]
    recovery_email = "recovery@example.com"
    with database() as db:
        db.add(User(name="Recovery Member", email=recovery_email, password_hash=hash_password(password)))
        db.commit()
    assert api_client.post("/api/auth/forgot-password", json={"email": recovery_email}).status_code == 200
    recovery_code = mailbox.pop()[1]
    monkeypatch.setattr(auth, "is_email_configured", lambda: False)
    assert verify(api_client, signup_code).status_code == 503
    assert api_client.post("/api/auth/reset-password", json={
        "email": recovery_email, "otp": recovery_code, "new_password": secrets.token_urlsafe(20),
    }).status_code == 503
    with database() as db:
        assert db.scalar(select(User).where(User.email == EMAIL)) is None
        assert all(record.attempts == 0 and not record.is_used for record in db.scalars(select(EmailOTP)))


def test_admin_creates_and_resets_account_without_email(api_client, database):
    admin_email = "operator@example.com"
    admin_password = secrets.token_urlsafe(24)
    original = secrets.token_urlsafe(24)
    replacement = secrets.token_urlsafe(24)
    with database() as db:
        admin = User(name="Operator", email=admin_email, password_hash=hash_password(admin_password),
                     role=UserRole.ADMIN)
        db.add(admin)
        db.commit()
        admin_id = admin.id

    def login(email, password):
        return api_client.post("/api/auth/login", json={"email": email, "password": password})

    admin_session = bearer(login(admin_email, admin_password))
    assert api_client.post("/api/settings/email/test", headers=admin_session).status_code == 503
    response = api_client.post("/api/admin/users", headers=admin_session, json={
        "name": "Managed Member", "email": EMAIL, "password": original,
    })
    assert response.status_code == 201
    user_id = response.json()["id"]
    endpoint = f"/api/admin/users/{user_id}"
    member_session = bearer(login(EMAIL, original))
    payload = {"password": replacement}
    assert api_client.put(endpoint, json=payload).status_code == 401
    assert api_client.put(endpoint, headers=member_session, json=payload).status_code == 403
    assert api_client.put(endpoint, headers=admin_session, json=payload).status_code == 400
    assert api_client.put(endpoint, headers=admin_session, json={
        **payload, "admin_password": secrets.token_urlsafe(24),
    }).status_code == 403
    assert api_client.get("/api/auth/me", headers=member_session).status_code == 200

    response = api_client.put(endpoint, headers=admin_session, json={
        **payload, "admin_password": admin_password,
    })
    assert response.status_code == 200
    assert all(value not in response.text for value in (admin_password, replacement, "password_hash"))
    assert api_client.get("/api/auth/me", headers=member_session).status_code == 401
    assert login(EMAIL, original).status_code == 401
    assert login(EMAIL, replacement).status_code == 200
    with database() as db:
        entry = db.scalar(select(ActivityLog).where(ActivityLog.action == "admin_reset_password"))
        assert entry.user_id == admin_id and entry.resource_id == user_id
        assert db.scalar(select(User.password_hash).where(User.email == EMAIL)).startswith("$argon2id$")
        assert db.scalar(select(EmailOTP)) is None
        db.execute(update(AuthRateLimit).where(
            AuthRateLimit.key == auth_digest("rate-limit", "admin-reset-actor", str(admin_id))
        ).values(count=10))
        db.commit()

    assert api_client.put(endpoint, headers=admin_session, json={
        "password": secrets.token_urlsafe(24), "admin_password": admin_password,
    }).status_code == 429
    assert login(EMAIL, replacement).status_code == 200
    assert api_client.put(endpoint, headers=admin_session, json={"name": "Renamed Member"}).status_code == 200
