import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app import main
from app.core.config import Settings


def production_settings(**overrides):
    values = {
        "app_env": "production",
        "database_url": "postgres://test_role:example%40value@db.example.com/test_db?channel_binding=require",
        "jwt_secret_key": secrets.token_urlsafe(48),
        "cors_allowed_origins": "https://app.example.com, https://admin.example.com",
    }
    return Settings(**(values | overrides))


def test_production_import_fails_clearly_without_environment():
    env = dict(os.environ, APP_ENV="production")
    result = subprocess.run(
        [sys.executable, "-c",
         "from app.core.config import Settings; Settings.model_config['env_file'] = None; import app.main"],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True,
    )
    assert result.returncode != 0
    assert "Missing production environment variables" in result.stderr
    for variable in ("DATABASE_URL", "JWT_SECRET_KEY", "CORS_ALLOWED_ORIGINS"):
        assert variable in result.stderr
    assert "RESEND_API_KEY" not in result.stderr and "EMAIL_FROM" not in result.stderr


def test_production_import_succeeds_without_resend():
    env = dict(
        os.environ, APP_ENV="production",
        DATABASE_URL="postgresql://test_role:example@db.example.com/test_db",
        JWT_SECRET_KEY=secrets.token_urlsafe(48),
        CORS_ALLOWED_ORIGINS="https://app.example.com",
    )
    result = subprocess.run(
        [sys.executable, "-c",
         "from app.core.config import Settings; Settings.model_config['env_file'] = None; import app.main"],
        cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("override", [
    {"database_url": "sqlite:////tmp/unsafe.db"},
    {"database_url": "postgresql://test_role:example@db.example.com/db?sslmode=require"},
    {"jwt_secret_key": "replace-" + "placeholder" * 4},
    {"cors_allowed_origins": "*"},
    {"ai_api_key": "local-test-value", "ai_api_base_url": "http://ai.example.com/v1"},
    {"cors_allowed_origins": "https://app.example.com/"},
    {"cors_allowed_origins": "http://app.example.com"},
])
def test_insecure_production_values_are_rejected(override):
    with pytest.raises(ValueError):
        production_settings(**override).validate_runtime()


def test_neon_url_is_normalized_and_tls_enforced():
    settings = production_settings()
    settings.validate_runtime()
    url = settings.sqlalchemy_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.password == "example@value"
    assert url.query["sslmode"] == "verify-full"
    assert url.query["sslrootcert"] == "system"
    assert url.query["channel_binding"] == "require"
    assert "example@value" not in str(url)


def test_cors_allows_only_explicit_frontend_origins(database, monkeypatch):
    monkeypatch.setattr(main, "get_settings", production_settings)
    app = main.create_app()
    headers = {
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Authorization, Content-Type",
    }
    with TestClient(app) as client:
        allowed = client.options("/api/auth/login", headers=headers | {"Origin": "https://app.example.com"})
        assert allowed.status_code == 200
        assert allowed.headers["access-control-allow-origin"] == "https://app.example.com"
        assert "access-control-allow-credentials" not in allowed.headers
        denied = client.options("/api/auth/login", headers=headers | {"Origin": "https://unrelated.onrender.com"})
        assert denied.status_code == 400
        assert "access-control-allow-origin" not in denied.headers
        assert client.get("/docs").status_code == 404
        assert app.debug is False


def test_health_returns_sanitized_503_on_database_failure(database, monkeypatch, api_client):
    def unavailable():
        raise OperationalError(None, None, ValueError("private connection detail"))

    monkeypatch.setattr(main.engine, "connect", unavailable)
    response = api_client.get("/health")
    assert response.status_code == 503
    assert response.json()["status"] == "unavailable"
    assert "private connection detail" not in response.text


@pytest.mark.parametrize(("render", "trust", "peer", "edge_headers", "expected"), [
    (True, True, "10.10.0.2", [b"1.1.1.1"], "1.1.1.1"),
    (True, True, "10.10.0.2", [b"::ffff:1.1.1.1"], "1.1.1.1"),
    (True, True, "10.10.0.2", [b"1.1.1.1", b"9.9.9.9"], "10.10.0.2"),
    (True, True, "10.10.0.2", [b"1.1.1.1, 9.9.9.9"], "10.10.0.2"),
    (True, True, "10.10.0.2", [b"127.0.0.1"], "10.10.0.2"),
    (True, True, "10.10.0.2", [], "10.10.0.2"),
    (True, True, "8.8.8.8", [b"1.1.1.1"], "8.8.8.8"),
    (True, False, "10.10.0.2", [b"1.1.1.1"], "10.10.0.2"),
    (False, True, "10.10.0.2", [b"1.1.1.1"], "10.10.0.2"),
])
def test_render_rate_limits_resolve_edge_addresses(monkeypatch, render, trust, peer, edge_headers, expected):
    from starlette.requests import Request

    from app.services import auth_limits

    monkeypatch.setattr(auth_limits, "get_settings", lambda: Settings(
        render=render, render_trust_edge_ip=trust
    ))
    for forwarded in (b"9.9.9.9", b"8.8.4.4"):
        request = Request({
            "type": "http",
            "client": (peer, 443),
            "headers": [(b"x-forwarded-for", forwarded), (b"x-real-ip", forwarded)] + [
                (b"cf-connecting-ip", value) for value in edge_headers
            ],
        })
        assert auth_limits.client_address(request) == expected
