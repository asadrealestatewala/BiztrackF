"""Linked companies: one owner running several separately registered businesses.

A "linked company" is an ordinary, fully separate workspace (tenant). Its records,
logo, invoice settings, roles and staff are its own. The only link is billing: it
has no paid subscription of its own and runs on the plan of its main company.

The link is stored in the linked workspace's ``settings`` JSON as
``parent_tenant_id``, so no schema change is needed. The main company is never
itself linked: links are one level deep.
"""
import logging
import os
import re
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models.platform import Tenant, Subscription, User
from ..models.rbac import TenantUser, Role
from .rbac_service import RBACService
from .ledger_seeding import create_default_chart_of_accounts

logger = logging.getLogger(__name__)

PARENT_KEY = "parent_tenant_id"
LINKED_PROVIDER = "linked"


def max_linked_companies() -> int:
    try:
        return max(0, int(os.getenv("MAX_LINKED_COMPANIES", "10")))
    except ValueError:
        return 10


def parent_tenant_id(tenant: Optional[Tenant]) -> Optional[str]:
    if tenant is None:
        return None
    settings = tenant.settings if isinstance(tenant.settings, dict) else {}
    value = settings.get(PARENT_KEY)
    return str(value) if value else None


def display_name(db: Session, tenant: Tenant) -> str:
    """The business name the company uses on its invoices, else the workspace name.

    Workspace names are often whatever was typed at sign-up (e.g. "workshop
    module"); the invoice settings hold the real registered company name.
    """
    from ..config.invoice_customization_models import InvoiceCustomization

    try:
        row = (
            db.query(InvoiceCustomization.company_name)
            .filter(
                InvoiceCustomization.tenant_id == tenant.id,
                InvoiceCustomization.is_active == True,  # noqa: E712
            )
            .first()
        )
        name = (row[0] or "").strip() if row else ""
    except Exception:
        name = ""
    return name or tenant.name


def _get_tenant(db: Session, tenant_id) -> Optional[Tenant]:
    try:
        tid = tenant_id if isinstance(tenant_id, uuid.UUID) else uuid.UUID(str(tenant_id))
    except (ValueError, TypeError):
        return None
    return db.query(Tenant).filter(Tenant.id == tid).first()


def main_company(db: Session, tenant: Tenant) -> Tenant:
    """The company whose plan pays for this one (itself, when not linked)."""
    pid = parent_tenant_id(tenant)
    if not pid:
        return tenant
    parent = _get_tenant(db, pid)
    return parent or tenant


def linked_companies(db: Session, main: Tenant) -> List[Tenant]:
    """Workspaces linked to ``main``. Small table, so filter in Python (works on JSON and JSONB)."""
    main_id = str(main.id)
    return [
        t for t in db.query(Tenant).all()
        if parent_tenant_id(t) == main_id and str(t.id) != main_id
    ]


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return (s or "company")[:40]


def _owner_membership(db: Session, tenant_id, user_id) -> Optional[TenantUser]:
    return (
        db.query(TenantUser)
        .filter(
            TenantUser.tenant_id == tenant_id,
            TenantUser.userId == user_id,
            TenantUser.isActive == True,  # noqa: E712
            TenantUser.role == "owner",
        )
        .first()
    )


def is_owner(db: Session, tenant_id, user_id) -> bool:
    return _owner_membership(db, tenant_id, user_id) is not None


def first_owner(db: Session, tenant_id) -> Optional[User]:
    tu = (
        db.query(TenantUser)
        .filter(
            TenantUser.tenant_id == tenant_id,
            TenantUser.isActive == True,  # noqa: E712
            TenantUser.role == "owner",
        )
        .order_by(TenantUser.joinedAt.asc())
        .first()
    )
    if not tu:
        return None
    return db.query(User).filter(User.id == tu.userId).first()


def create_linked_company(
    db: Session,
    main: Tenant,
    name: str,
    owner: User,
    created_by,
    description: Optional[str] = None,
) -> Tenant:
    """Create a brand-new, empty workspace linked to ``main`` and make ``owner`` its owner.

    Nothing is copied from the main company: separate businesses keep separate
    customers, vehicles, invoices, logos, bank details and staff.
    """
    name = (name or "").strip()
    if len(name) < 2:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Enter the company name")
    if len(name) > 120:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Company name is too long")

    if parent_tenant_id(main):
        main = main_company(db, main)

    existing = linked_companies(db, main)
    if len(existing) >= max_linked_companies():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"You can link up to {max_linked_companies()} companies. Contact support for more.",
        )
    lower = name.lower()
    if main.name.strip().lower() == lower or any(t.name.strip().lower() == lower for t in existing):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A company with this name is already linked",
        )

    main_sub = (
        db.query(Subscription)
        .filter(Subscription.tenant_id == main.id)
        .order_by(Subscription.createdAt.desc())
        .first()
    )
    if not main_sub or not main_sub.planId:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The main company has no plan yet, so a company can't be linked to it",
        )

    main_settings = main.settings if isinstance(main.settings, dict) else {}
    settings = {
        PARENT_KEY: str(main.id),
        "linked_at": datetime.utcnow().isoformat(),
    }
    for key in ("plan_type", "features", "max_projects", "max_users"):
        if key in main_settings:
            settings[key] = main_settings[key]

    tenant = Tenant(
        name=name,
        domain=f"{_slug(name)}-{str(uuid.uuid4())[:8]}",
        description=description or f"{name} workspace",
        settings=settings,
        isActive=True,
        # Access is checked against the main company's subscription (see tenant middleware).
        stripe_required=bool(getattr(main, "stripe_required", True)),
    )
    db.add(tenant)
    db.flush()

    db.add(
        Subscription(
            tenant_id=tenant.id,
            planId=main_sub.planId,
            status="active",
            isActive=True,
            startDate=datetime.utcnow(),
            endDate=None,
            autoRenew=False,
            payment_provider=LINKED_PROVIDER,
        )
    )
    db.commit()
    db.refresh(tenant)

    roles = RBACService.create_default_roles(db, str(tenant.id))
    owner_role = next((r for r in roles if r.name == "owner"), None) or (
        db.query(Role).filter(Role.tenant_id == tenant.id, Role.name == "owner").first()
    )
    if not owner_role:
        raise HTTPException(status_code=500, detail="Failed to create owner role")

    db.add(
        TenantUser(
            tenant_id=tenant.id,
            userId=owner.id,
            role_id=owner_role.id,
            role=owner_role.name,
            custom_permissions=[],
            isActive=True,
            invitedBy=created_by,
            joinedAt=datetime.utcnow(),
        )
    )
    db.commit()

    try:
        create_default_chart_of_accounts(tenant_id=str(tenant.id), created_by=str(owner.id), db=db)
    except Exception as exc:  # same as normal sign-up: don't fail the company over ledger seeding
        logger.warning("Ledger seeding failed for linked company %s: %s", tenant.id, exc)

    return tenant


def link_existing_company(db: Session, tenant: Tenant, main: Tenant) -> Tenant:
    """Put an already registered workspace on ``main``'s plan. Its own data is untouched."""
    if str(tenant.id) == str(main.id):
        raise HTTPException(status_code=400, detail="A company can't be linked to itself")
    if parent_tenant_id(main):
        raise HTTPException(status_code=400, detail="Pick the main company, not one that is already linked")
    if linked_companies(db, tenant):
        raise HTTPException(
            status_code=400,
            detail="This company already has companies linked to it, so it can't be linked to another",
        )
    if len(linked_companies(db, main)) >= max_linked_companies():
        raise HTTPException(status_code=400, detail=f"The main company already has {max_linked_companies()} linked companies")
    settings = dict(tenant.settings) if isinstance(tenant.settings, dict) else {}
    settings[PARENT_KEY] = str(main.id)
    settings["linked_at"] = datetime.utcnow().isoformat()
    tenant.settings = settings  # reassign so SQLAlchemy sees the JSON change
    db.commit()
    db.refresh(tenant)
    return tenant


def remove_linked_company(db: Session, tenant: Tenant, by_user_id) -> Tenant:
    """Owner removes an extra company: it is switched off and hidden, not wiped.

    Its records stay in the database so the console can restore it (Activate)
    or delete it for good. The main company can never be removed this way.
    """
    if not parent_tenant_id(tenant):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="This is your main company, so it can't be removed here",
        )
    if not tenant.isActive:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This company is already removed")
    settings = dict(tenant.settings) if isinstance(tenant.settings, dict) else {}
    settings["removed_at"] = datetime.utcnow().isoformat()
    settings["removed_by"] = str(by_user_id)
    tenant.settings = settings
    tenant.isActive = False
    db.commit()
    db.refresh(tenant)
    return tenant


def unlink_company(db: Session, tenant: Tenant) -> Tenant:
    """Stop billing ``tenant`` through its main company. It gets a 14-day trial of its own."""
    from datetime import timedelta

    if not parent_tenant_id(tenant):
        raise HTTPException(status_code=400, detail="This company isn't linked")
    settings = dict(tenant.settings) if isinstance(tenant.settings, dict) else {}
    settings.pop(PARENT_KEY, None)
    settings.pop("linked_at", None)
    settings["unlinked_at"] = datetime.utcnow().isoformat()
    tenant.settings = settings
    sub = (
        db.query(Subscription)
        .filter(Subscription.tenant_id == tenant.id)
        .order_by(Subscription.createdAt.desc())
        .first()
    )
    if sub and sub.payment_provider == LINKED_PROVIDER:
        sub.status = "trial"
        sub.endDate = datetime.utcnow() + timedelta(days=14)
        sub.payment_provider = None
    db.commit()
    db.refresh(tenant)
    return tenant
