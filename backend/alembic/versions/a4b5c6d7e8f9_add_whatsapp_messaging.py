"""add whatsapp messages, broadcasts, opt-outs and webhook settings

Revision ID: a4b5c6d7e8f9
Revises: z3a4b5c6d7e8
Create Date: 2026-11-29 09:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from migration_utils import column_exists, index_exists, table_exists


revision: str = "a4b5c6d7e8f9"
down_revision: Union[str, None] = "z3a4b5c6d7e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    settings = "tenant_whatsapp_settings"
    if not column_exists(settings, "webhook_token"):
        op.add_column(settings, sa.Column("webhook_token", sa.String(64), nullable=True))
    if not index_exists(settings, "ix_tenant_whatsapp_settings_webhook_token"):
        op.create_index("ix_tenant_whatsapp_settings_webhook_token", settings, ["webhook_token"], unique=True)
    if not column_exists(settings, "webhook_secret_encrypted"):
        op.add_column(settings, sa.Column("webhook_secret_encrypted", sa.Text(), nullable=True))
    if not column_exists(settings, "last_inbound_at"):
        op.add_column(settings, sa.Column("last_inbound_at", sa.DateTime(), nullable=True))

    if not table_exists("whatsapp_messages"):
        op.create_table(
            "whatsapp_messages",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("direction", sa.String(3), nullable=False),
            sa.Column("phone", sa.String(32), nullable=False),
            sa.Column("contact_name", sa.String(255), nullable=True),
            sa.Column("body", sa.Text(), nullable=True),
            sa.Column("message_type", sa.String(30), nullable=False, server_default="text"),
            sa.Column("template_name", sa.String(255), nullable=True),
            sa.Column("kind", sa.String(30), nullable=False, server_default="notification"),
            sa.Column("status", sa.String(20), nullable=False, server_default="sent"),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("lead_id", UUID, nullable=True),
            sa.Column("customer_id", UUID, nullable=True),
            sa.Column("broadcast_id", UUID, nullable=True),
            sa.Column("user_id", UUID, nullable=True),
            sa.Column("provider_event_id", sa.String(255), nullable=True),
            sa.Column("read_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("tenant_id", "provider_event_id", name="uq_whatsapp_messages_tenant_event"),
        )
        op.create_index(
            "ix_whatsapp_messages_tenant_phone_created", "whatsapp_messages", ["tenant_id", "phone", "created_at"]
        )
        op.create_index("ix_whatsapp_messages_tenant_created", "whatsapp_messages", ["tenant_id", "created_at"])
        op.create_index("ix_whatsapp_messages_broadcast", "whatsapp_messages", ["broadcast_id"])

    if not table_exists("whatsapp_broadcasts"):
        op.create_table(
            "whatsapp_broadcasts",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("template_name", sa.String(255), nullable=False),
            sa.Column("language", sa.String(20), nullable=True),
            sa.Column("body_params", sa.JSON(), nullable=True),
            sa.Column("audience", sa.String(20), nullable=False, server_default="customers"),
            sa.Column("status", sa.String(20), nullable=False, server_default="queued"),
            sa.Column("total_recipients", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("sent_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("failed_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("skipped_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_by_id", UUID, nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_whatsapp_broadcasts_tenant_id", "whatsapp_broadcasts", ["tenant_id"])

    if not table_exists("whatsapp_opt_outs"):
        op.create_table(
            "whatsapp_opt_outs",
            sa.Column("id", UUID, primary_key=True),
            sa.Column("tenant_id", UUID, sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
            sa.Column("phone", sa.String(32), nullable=False),
            sa.Column("source", sa.String(30), nullable=False, server_default="manual"),
            sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("tenant_id", "phone", name="uq_whatsapp_opt_outs_tenant_phone"),
        )


def downgrade() -> None:
    for table in ("whatsapp_opt_outs", "whatsapp_broadcasts", "whatsapp_messages"):
        if table_exists(table):
            op.drop_table(table)
    settings = "tenant_whatsapp_settings"
    if index_exists(settings, "ix_tenant_whatsapp_settings_webhook_token"):
        op.drop_index("ix_tenant_whatsapp_settings_webhook_token", table_name=settings)
    for column in ("last_inbound_at", "webhook_secret_encrypted", "webhook_token"):
        if column_exists(settings, column):
            op.drop_column(settings, column)
