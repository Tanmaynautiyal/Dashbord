"""Persist read and dismissal state per user.

Revision ID: b31f4e0a97cd
Revises: 4f3a1d62c8b7
"""

import sqlalchemy as sa
from alembic import op

revision = "b31f4e0a97cd"
down_revision = "4f3a1d62c8b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_notification_states",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("notification_id", sa.String(100), nullable=False),
        sa.Column("unread", sa.Boolean(), nullable=False),
        sa.Column("dismissed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "notification_id"),
    )


def downgrade() -> None:
    op.drop_table("user_notification_states")
