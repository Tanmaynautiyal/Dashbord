from hmac import compare_digest
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security import decode_access_token, session_signature
from app.dependencies.database import get_db
from app.models.user import User


bearer_scheme = HTTPBearer(auto_error=False)


def authenticated_user(credentials: HTTPAuthorizationCredentials | None, db: Session) -> User | None:
    claims = decode_access_token(credentials.credentials) if credentials else None
    if claims is None:
        return None
    subject, signature = claims
    try:
        user_id = UUID(subject)
    except ValueError:
        return None
    user = db.get(User, user_id)
    if user is None or not compare_digest(signature, session_signature(user)):
        return None
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    user = authenticated_user(credentials, db)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account is inactive.")
    return user


def get_optional_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User | None:
    user = authenticated_user(credentials, db)
    return user if user and user.is_active else None
