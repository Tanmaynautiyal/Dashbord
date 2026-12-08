import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import case, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.security import auth_digest, create_access_token, hash_password, session_signature, verify_password
from app.dependencies.auth import get_current_user
from app.dependencies.database import get_db
from app.models.otp import EmailOTP
from app.models.user import User, UserRole
from app.schemas.user import (
    ChangePasswordRequest, ForgotPasswordRequest, ForgotPasswordResponse, LoginResponse,
    RegisterInitiateRequest, RegisterInitiateResponse, RegisterVerifyRequest,
    ResetPasswordRequest, UserLogin, UserResponse,
)
from app.services.activity import log_activity
from app.services.auth_limits import apply_limits, client_address, limit_email_delivery, purge_expired_auth_records
from app.services.email_service import EmailDeliveryError, is_email_configured, send_otp_email

router = APIRouter(prefix="/auth", tags=["Authentication"])
DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))
OTP_ATTEMPTS = 5


def record_activity(db: Session, user: User, action: str) -> None:
    try:
        log_activity(db, user=user, action=action, resource_type="user", resource_id=str(user.id))
    except SQLAlchemyError:
        db.rollback()


def issue_otp(db: Session, email: str, purpose: str, payload: str | None = None, binding: str = "") -> None:
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.execute(update(EmailOTP).where(
        EmailOTP.email == email, EmailOTP.purpose == purpose, EmailOTP.is_used.is_(False)
    ).values(is_used=True, payload_data=None))
    db.add(EmailOTP(
        email=email,
        purpose=purpose,
        code_digest=auth_digest("otp", email, purpose, binding, code),
        payload_data=payload,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    ))
    db.flush()
    try:
        send_otp_email(email, code, purpose)
    except EmailDeliveryError:
        db.rollback()
        raise
    db.commit()


def claim_otp(db: Session, email: str, purpose: str, code: str, binding: str = "") -> EmailOTP:
    digest = auth_digest("otp", email, purpose, binding, code)
    matches = EmailOTP.code_digest == digest
    exhausted = EmailOTP.attempts + 1 >= OTP_ATTEMPTS
    record = db.scalar(update(EmailOTP).where(
        EmailOTP.email == email,
        EmailOTP.purpose == purpose,
        EmailOTP.is_used.is_(False),
        EmailOTP.expires_at > datetime.now(timezone.utc),
    ).values(
        attempts=EmailOTP.attempts + 1,
        is_used=matches | exhausted,
        payload_data=case((exhausted & ~matches, None), else_=EmailOTP.payload_data),
    ).returning(EmailOTP))
    if record is None or not secrets.compare_digest(record.code_digest, digest):
        db.commit()
        raise HTTPException(400, "Invalid or expired verification code. Request a new code.")
    return record


@router.get("/email-status")
@router.get("/smtp-status", include_in_schema=False)
def email_status() -> dict[str, bool | str]:
    configured = is_email_configured()
    return {"configured": configured, "mode": "resend" if configured else "unavailable"}


def require_email_auth() -> None:
    if not is_email_configured():
        raise HTTPException(503, "Self-service registration and recovery are unavailable. Contact your administrator.")


_EMAIL_AUTH = [Depends(require_email_auth)]


@router.post("/register", dependencies=_EMAIL_AUTH, response_model=RegisterInitiateResponse, status_code=202)
@router.post("/register-otp", dependencies=_EMAIL_AUTH, response_model=RegisterInitiateResponse)
def request_registration_otp(
    request_data: RegisterInitiateRequest, request: Request, db: Session = Depends(get_db),
) -> RegisterInitiateResponse:
    limit_email_delivery(db, request, request_data.email)
    purge_expired_auth_records(db)
    if db.scalar(select(User.id).where(User.email == request_data.email)) is not None:
        raise HTTPException(409, "An account with this email already exists. Please log in.")
    payload = json.dumps({"name": request_data.name, "password_hash": hash_password(request_data.password)})
    try:
        issue_otp(db, request_data.email, "registration", payload)
    except EmailDeliveryError:
        raise HTTPException(503, "Email delivery is temporarily unavailable. Try again later.") from None
    return RegisterInitiateResponse(message="Verification code sent to your email.", email=request_data.email)


@router.post("/verify-registration-otp", dependencies=_EMAIL_AUTH, response_model=LoginResponse)
def verify_registration_otp(
    verify_data: RegisterVerifyRequest, request: Request, db: Session = Depends(get_db),
) -> LoginResponse:
    apply_limits(db, ("otp-verify-ip", client_address(request), 60, 600))
    record = claim_otp(db, verify_data.email, "registration", verify_data.otp)
    user_info = json.loads(record.payload_data)
    record.payload_data = None
    if db.scalar(select(User.id).where(User.email == verify_data.email)) is not None:
        db.commit()
        raise HTTPException(409, "An account with this email already exists. Please log in.")
    user = User(
        name=user_info["name"], email=verify_data.email, password_hash=user_info["password_hash"],
        role=UserRole.USER, is_active=True,
    )
    db.add(user)
    try:
        db.flush()
        token = create_access_token(user)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this email already exists. Please log in.") from None
    record_activity(db, user, "register")
    return LoginResponse(
        message="Registration verified successfully! Welcome to the dashboard.",
        access_token=token, user=user,
    )


@router.post("/login", response_model=LoginResponse)
def login_user(credentials: UserLogin, request: Request, db: Session = Depends(get_db)) -> LoginResponse:
    apply_limits(
        db, ("login-ip", client_address(request), 60, 600),
        ("login-email", credentials.email, 10, 600),
    )
    user = db.scalar(select(User).where(User.email == credentials.email))
    valid = verify_password(credentials.password, user.password_hash if user else DUMMY_PASSWORD_HASH)
    if user is None or not valid:
        raise HTTPException(401, "Invalid email or password.")
    if not user.is_active:
        raise HTTPException(403, "This account is inactive.")
    token = create_access_token(user)
    record_activity(db, user, "login")
    return LoginResponse(message="Login successful.", access_token=token, user=user)


@router.post("/forgot-password", dependencies=_EMAIL_AUTH, response_model=ForgotPasswordResponse)
def forgot_password(
    request_data: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db),
) -> ForgotPasswordResponse:
    limit_email_delivery(db, request, request_data.email)
    purge_expired_auth_records(db)
    user = db.scalar(select(User).where(
        User.email == request_data.email, User.is_active.is_(True)
    ).with_for_update())
    if user is not None:
        try:
            issue_otp(db, user.email, "forgot_password", binding=session_signature(user))
        except EmailDeliveryError:
            pass  # Keep the recovery response independent of account existence.
    return ForgotPasswordResponse(
        message="If the account is eligible, a reset code will be emailed. If it does not arrive, try again later.",
        email=request_data.email,
    )


@router.post("/reset-password", dependencies=_EMAIL_AUTH)
def reset_password(
    reset_data: ResetPasswordRequest, request: Request, db: Session = Depends(get_db),
) -> dict[str, str]:
    apply_limits(db, ("otp-verify-ip", client_address(request), 60, 600))
    user = db.scalar(select(User).where(
        User.email == reset_data.email, User.is_active.is_(True)
    ).with_for_update())
    if user is None:
        raise HTTPException(400, "Invalid or expired verification code. Request a new code.")
    claim_otp(db, user.email, "forgot_password", reset_data.otp, binding=session_signature(user))
    user.password_hash = hash_password(reset_data.new_password)
    db.commit()
    record_activity(db, user, "reset_password")
    return {"message": "Password reset successfully! You can now log in with your new password."}


@router.post("/change-password", response_model=LoginResponse)
def change_password(
    change_data: ChangePasswordRequest, current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LoginResponse:
    user = db.scalar(select(User).where(User.id == current_user.id).with_for_update()
                     .execution_options(populate_existing=True))
    if user is None or not user.is_active or not verify_password(change_data.current_password, user.password_hash):
        raise HTTPException(400, "Current password does not match our records.")
    user.password_hash = hash_password(change_data.new_password)
    db.flush()
    token = create_access_token(user)
    db.commit()
    record_activity(db, user, "change_password")
    return LoginResponse(message="Your password has been changed successfully.", access_token=token, user=user)


@router.get("/me", response_model=UserResponse)
def get_current_user_profile(current_user: User = Depends(get_current_user)) -> User:
    return current_user
