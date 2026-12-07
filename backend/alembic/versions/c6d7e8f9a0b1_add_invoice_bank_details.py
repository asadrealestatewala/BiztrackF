"""add bank detail fields to invoice_customizations

Revision ID: c6d7e8f9a0b1
Revises: b5c6d7e8f9a0
Create Date: 2026-12-07 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from migration_utils import column_exists


revision: str = "c6d7e8f9a0b1"
down_revision: Union[str, None] = "b5c6d7e8f9a0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "invoice_customizations"
COLUMNS = (
    ("bank_account_name", sa.String(255)),
    ("bank_name", sa.String(255)),
    ("bank_iban", sa.String(64)),
    ("bank_swift_bic", sa.String(32)),
)


def upgrade() -> None:
    for name, col_type in COLUMNS:
        if not column_exists(TABLE, name):
            op.add_column(TABLE, sa.Column(name, col_type, nullable=True))


def downgrade() -> None:
    for name, _ in COLUMNS:
        if column_exists(TABLE, name):
            op.drop_column(TABLE, name)
