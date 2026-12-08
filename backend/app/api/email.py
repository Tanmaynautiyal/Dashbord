from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.dependencies.database import get_db
from app.dependencies.roles import require_roles
from app.models.user import User, UserRole
from app.services.auth_limits import limit_email_delivery
from app.services.email_service import EmailDeliveryError, is_email_configured, send_email

router = APIRouter(prefix="/settings/email", tags=["Email delivery"])


@router.post("/test")
def test_email(
    request: Request, admin: User = Depends(require_roles(UserRole.ADMIN)), db: Session = Depends(get_db),
) -> dict[str, str]:
    if not is_email_configured():
        raise HTTPException(503, "Email delivery is disabled.")
    limit_email_delivery(db, request, admin.email)
    try:
        send_email(admin.email, "Dev Productivity email test", "Transactional email delivery is configured.")
    except EmailDeliveryError:
        raise HTTPException(503, "Email delivery is temporarily unavailable.") from None
    return {"message": "The provider accepted a test email for your admin address."}
