"""add platform mailbox messages

Revision ID: b5c6d7e8f9a0
Revises: a4b5c6d7e8f9
Create Date: 2026-11-30 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from migration_utils import index_exists, table_exists


revision: str = "b5c6d7e8f9a0"
down_revision: Union[str, None] = "a4b5c6d7e8f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UUID = postgresql.UUID(as_uuid=True)
TABLE = "platform_mail_messages"


def upgrade() -> None:
    if not table_exists(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", UUID, primary_key=True),
            sa.Column("thread_id", UUID, nullable=False),
            sa.Column("direction", sa.String(3), nullable=False),
            sa.Column("from_email", sa.String(320), nullable=False),
            sa.Column("from_name", sa.String(255), nullable=True),
            sa.Column("to_emails", sa.JSON(), nullable=True),
            sa.Column("cc_emails", sa.JSON(), nullable=True),
            sa.Column("subject", sa.String(998), nullable=False, server_default=""),
            sa.Column("subject_key", sa.String(998), nullable=False, server_default=""),
            sa.Column("text_body", sa.Text(), nullable=True),
            sa.Column("html_body", sa.Text(), nullable=True),
            sa.Column("snippet", sa.String(300), nullable=True),
            sa.Column("rfc_message_id", sa.String(998), nullable=True),
            sa.Column("in_reply_to", sa.String(998), nullable=True),
            sa.Column("references", sa.Text(), nullable=True),
            sa.Column("provider_id", sa.String(255), nullable=True, unique=True),
            sa.Column("status", sa.String(20), nullable=False, server_default="received"),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("attachments", sa.JSON(), nullable=True),
            sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_starred", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("deleted_at", sa.DateTime(), nullable=True),
            sa.Column("sent_by_user_id", UUID, nullable=True),
            sa.Column("sent_by_name", sa.String(255), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )
    if not index_exists(TABLE, "ix_platform_mail_thread_created"):
        op.create_index("ix_platform_mail_thread_created", TABLE, ["thread_id", "created_at"])
    if not index_exists(TABLE, "ix_platform_mail_created"):
        op.create_index("ix_platform_mail_created", TABLE, ["created_at"])
    if not index_exists(TABLE, "ix_platform_mail_rfc_message_id"):
        op.create_index("ix_platform_mail_rfc_message_id", TABLE, ["rfc_message_id"])


def downgrade() -> None:
    if table_exists(TABLE):
        op.drop_table(TABLE)
