from uuid import UUID

from sqlalchemy import Boolean, ForeignKey, String, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class UserNotificationState(Base):
    __tablename__ = "user_notification_states"

    user_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    notification_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    unread: Mapped[bool] = mapped_column(Boolean, nullable=False)
    dismissed: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
