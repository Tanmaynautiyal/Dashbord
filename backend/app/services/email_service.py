import logging

import httpx

from app.core.config import get_settings


logger = logging.getLogger(__name__)


class EmailDeliveryError(Exception):
    pass


def is_email_configured() -> bool:
    settings = get_settings()
    return bool(settings.resend_api_key and settings.email_from)


def send_email(recipient: str, subject: str, body: str) -> None:
    settings = get_settings()
    if not is_email_configured():
        raise EmailDeliveryError("Email delivery is unavailable.")
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0), trust_env=False) as client:
            response = client.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {settings.resend_api_key.get_secret_value()}"},
                json={
                    "from": f"Dev Productivity <{settings.email_from}>",
                    "to": [recipient],
                    "subject": subject,
                    "text": body,
                },
            )
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        logger.warning("Transactional email provider rejected a request (HTTP %s).", exc.response.status_code)
        raise EmailDeliveryError("Email delivery is unavailable.") from None
    except httpx.RequestError:
        logger.warning("Transactional email provider request failed.")
        raise EmailDeliveryError("Email delivery is unavailable.") from None


def send_otp_email(recipient: str, code: str, purpose: str) -> None:
    action = "verify your registration" if purpose == "registration" else "reset your password"
    send_email(
        recipient,
        "Your Dev Productivity verification code",
        f"Use this code to {action}: {code}\n\nIt expires in 10 minutes. "
        "If you did not make this request, you can ignore this email.",
    )
