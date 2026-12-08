import hmac
import json
from datetime import datetime, timedelta, timezone

import jwt
from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from app.core.config import get_settings
from app.models.user import User

password_hasher = PasswordHash.recommended()
JWT_ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(password, password_hash)
    except (UnknownHashError, ValueError):
        return False


def auth_digest(purpose: str, *values: str) -> str:
    key = get_settings().jwt_secret_key.get_secret_value().encode()
    return hmac.digest(key, json.dumps([purpose, *values]).encode(), "sha256").hex()


def session_signature(user: User) -> str:
    return auth_digest("session", str(user.id), user.email, user.role.value, user.password_hash)


def create_access_token(user: User) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.id),
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
        "session": session_signature(user),
    }
    return jwt.encode(payload, settings.jwt_secret_key.get_secret_value(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> tuple[str, str] | None:
    settings = get_settings()
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "iat", "exp", "session"]},
        )
    except InvalidTokenError:
        return None
    signature = payload["session"]
    if not isinstance(signature, str) or len(signature) != 64 or not signature.isascii():
        return None
    return payload["sub"], signature
