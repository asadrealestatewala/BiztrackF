"""add platformRole to users (console team roles)

Additive and nullable: existing rows are unchanged. A super_admin with an empty
platformRole is treated as a platform owner, so current console owners keep full access.

Revision ID: y2z3a4b5c6d7
Revises: 650137c7f403
Create Date: 2026-11-28 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from migration_utils import column_exists


revision: str = "y2z3a4b5c6d7"
down_revision: Union[str, None] = "650137c7f403"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if not column_exists("users", "platformRole"):
        op.add_column("users", sa.Column("platformRole", sa.String(), nullable=True))


def downgrade() -> None:
    if column_exists("users", "platformRole"):
        op.drop_column("users", "platformRole")
