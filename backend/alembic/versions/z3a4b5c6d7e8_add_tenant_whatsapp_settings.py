"""add tenant_whatsapp_settings

Revision ID: z3a4b5c6d7e8
Revises: y2z3a4b5c6d7
Create Date: 2026-11-29 08:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from migration_utils import table_exists


revision: str = "z3a4b5c6d7e8"
down_revision: Union[str, None] = "y2z3a4b5c6d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if table_exists("tenant_whatsapp_settings"):
        return

    op.create_table(
        "tenant_whatsapp_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False, server_default="botlinkd"),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("app_key_encrypted", sa.Text(), nullable=True),
        sa.Column("auth_key_encrypted", sa.Text(), nullable=True),
        sa.Column("sender_number", sa.String(length=50), nullable=True),
        sa.Column("template_language", sa.String(length=20), nullable=True),
        sa.Column("mot_confirmation_template", sa.String(length=255), nullable=True),
        sa.Column("mot_reminder_template", sa.String(length=255), nullable=True),
        sa.Column("mot_cancellation_template", sa.String(length=255), nullable=True),
        sa.Column("mot_expired_template", sa.String(length=255), nullable=True),
        sa.Column("job_card_template", sa.String(length=255), nullable=True),
        sa.Column("last_test_at", sa.DateTime(), nullable=True),
        sa.Column("last_test_ok", sa.Boolean(), nullable=True),
        sa.Column("last_test_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", name="uq_tenant_whatsapp_settings_tenant"),
    )
    op.create_index("ix_tenant_whatsapp_settings_tenant_id", "tenant_whatsapp_settings", ["tenant_id"])


def downgrade() -> None:
    if table_exists("tenant_whatsapp_settings"):
        op.drop_index("ix_tenant_whatsapp_settings_tenant_id", table_name="tenant_whatsapp_settings")
        op.drop_table("tenant_whatsapp_settings")
