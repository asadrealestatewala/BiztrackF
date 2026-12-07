"""make product SKU unique per workspace instead of across all workspaces

Revision ID: d7e8f9a0b1c2
Revises: c6d7e8f9a0b1
Create Date: 2026-12-07 12:30:00.000000

products.sku was created (by create_all) with unique=True, so one workspace's
SKU blocked every other workspace from using it. This swaps the global unique
index for a unique index on (tenant_id, sku). No rows are changed. The new
index cannot fail on existing data, because SKUs are already unique globally.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7e8f9a0b1c2"
down_revision: Union[str, None] = "c6d7e8f9a0b1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TENANT_SKU_INDEX = "uq_products_tenant_sku"
SKU_INDEX = "ix_products_sku"


def _sku_only_unique_names(insp) -> tuple[list[str], list[str]]:
    """Unique indexes and unique constraints that cover only products.sku."""
    indexes = [
        ix["name"]
        for ix in insp.get_indexes("products")
        if ix.get("unique") and list(ix.get("column_names") or []) == ["sku"]
    ]
    constraints = [
        uc["name"]
        for uc in insp.get_unique_constraints("products")
        if list(uc.get("column_names") or []) == ["sku"]
    ]
    # A unique constraint is also reported as an index; drop it as a constraint.
    indexes = [name for name in indexes if name not in constraints]
    return indexes, constraints


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("products"):
        return

    existing = {ix["name"] for ix in insp.get_indexes("products")}
    if TENANT_SKU_INDEX not in existing:
        op.create_index(
            TENANT_SKU_INDEX, "products", ["tenant_id", "sku"], unique=True
        )

    indexes, constraints = _sku_only_unique_names(insp)
    for name in constraints:
        op.drop_constraint(name, "products", type_="unique")
    for name in indexes:
        op.drop_index(name, table_name="products")

    existing = {ix["name"] for ix in sa.inspect(op.get_bind()).get_indexes("products")}
    if SKU_INDEX not in existing:
        op.create_index(SKU_INDEX, "products", ["sku"], unique=False)


def downgrade() -> None:
    # Going back to a global unique SKU can fail once two workspaces share a
    # SKU, so the downgrade only removes the per-workspace index and keeps a
    # plain lookup index on sku.
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("products"):
        return
    existing = {ix["name"] for ix in insp.get_indexes("products")}
    if TENANT_SKU_INDEX in existing:
        op.drop_index(TENANT_SKU_INDEX, table_name="products")
