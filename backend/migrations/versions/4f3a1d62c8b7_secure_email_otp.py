"""Manage OTP storage and durable auth limits.

Revision ID: 4f3a1d62c8b7
Revises: 0cd83926588e
"""

import sqlalchemy as sa
from alembic import context, op

revision = "4f3a1d62c8b7"
down_revision = "0cd83926588e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Older app versions could create this table outside Alembic.
    has_legacy_table = not context.is_offline_mode() and sa.inspect(op.get_bind()).has_table("email_otps")
    if has_legacy_table:
        op.execute(sa.text("UPDATE email_otps SET is_used = true, otp_code = '', payload_data = NULL"))
        with op.batch_alter_table("email_otps") as batch:
            batch.alter_column("otp_code", new_column_name="code_digest", existing_type=sa.String(10),
                               type_=sa.String(64), existing_nullable=False)
            batch.add_column(sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"))
    else:
        op.create_table(
            "email_otps",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False),
            sa.Column("code_digest", sa.String(64), nullable=False),
            sa.Column("purpose", sa.String(50), nullable=False),
            sa.Column("payload_data", sa.Text()),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("is_used", sa.Boolean(), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_email_otps_email", "email_otps", ["email"])

    op.create_index(
        "uq_email_otps_active", "email_otps", ["email", "purpose"], unique=True,
        postgresql_where=sa.text("is_used = false"), sqlite_where=sa.text("is_used = 0"),
    )
    op.create_table(
        "auth_rate_limits",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_auth_rate_limits_expires_at", "auth_rate_limits", ["expires_at"])


def downgrade() -> None:
    op.drop_table("auth_rate_limits")
    op.drop_index("uq_email_otps_active", table_name="email_otps")
    op.execute(sa.text("UPDATE email_otps SET is_used = true, code_digest = '', payload_data = NULL"))
    with op.batch_alter_table("email_otps") as batch:
        batch.drop_column("attempts")
        batch.alter_column("code_digest", new_column_name="otp_code", existing_type=sa.String(64),
                           type_=sa.String(10), existing_nullable=False)
