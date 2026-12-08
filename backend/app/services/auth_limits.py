from datetime import datetime, timedelta, timezone
from ipaddress import ip_address, ip_network

from fastapi import HTTPException, Request
from sqlalchemy import case, delete, or_
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import auth_digest
from app.models.otp import AuthRateLimit, EmailOTP


def apply_limits(db: Session, *limits: tuple[str, str, int, int]) -> None:
    """Reserve all counters together, before performing expensive work or sending email."""
    now = datetime.now(timezone.utc)
    insert = postgres_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    expired = AuthRateLimit.expires_at <= now
    for scope, subject, maximum, seconds in limits:
        expires_at = now + timedelta(seconds=seconds)
        statement = insert(AuthRateLimit).values(
            key=auth_digest("rate-limit", scope, subject), count=1, expires_at=expires_at
        )
        reserved = db.scalar(statement.on_conflict_do_update(
            index_elements=[AuthRateLimit.key],
            set_={
                "count": case((expired, 1), else_=AuthRateLimit.count + 1),
                "expires_at": case((expired, expires_at), else_=AuthRateLimit.expires_at),
            },
            where=or_(expired, AuthRateLimit.count < maximum),
        ).returning(AuthRateLimit.key))
        if reserved is None:
            db.rollback()
            raise HTTPException(429, "Too many attempts. Try again later.", headers={"Retry-After": str(seconds)})
    db.commit()


# Render Free receives public requests through its edge and rejects private network ingress.
_PRIVATE_PROXY_NETWORKS = tuple(map(ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "fc00::/7", "::1/128",
)))


def client_address(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    settings = get_settings()
    if not (settings.render and settings.render_trust_edge_ip):
        return peer

    # Uvicorn proxy rewriting must be disabled to keep request.client as the socket peer.
    edge_values = request.headers.getlist("CF-Connecting-IP")
    if len(edge_values) != 1 or "%" in edge_values[0]:
        return peer
    try:
        peer_address = ip_address(peer)
        if not any(peer_address in network for network in _PRIVATE_PROXY_NETWORKS):
            return peer
        visitor = ip_address(edge_values[0])
        visitor = getattr(visitor, "ipv4_mapped", None) or visitor
    except ValueError:
        return peer
    return str(visitor) if visitor.is_global and not visitor.is_multicast else peer


def limit_email_delivery(db: Session, request: Request, email: str) -> None:
    apply_limits(
        db,
        ("mail-global", "", 80, 86400),
        ("mail-ip", client_address(request), 15, 600),
        ("mail-email-hour", email, 3, 3600),
        ("mail-email-minute", email, 1, 60),
    )


def purge_expired_auth_records(db: Session) -> None:
    now = datetime.now(timezone.utc)
    db.execute(delete(AuthRateLimit).where(AuthRateLimit.expires_at <= now))
    db.execute(delete(EmailOTP).where(EmailOTP.expires_at <= now))
    db.commit()
