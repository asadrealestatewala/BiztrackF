from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy.orm import Session
from typing import Optional, List

from .....config.database import get_db
from .....api.dependencies import get_current_user
from .schemas import (
    TenantStatusUpdate, TenantDeleteRequest, TenantStripeToggle, TenantUserPasswordReset, TenantAdminUserCreate,
    LinkedCompanyAdminCreate, LinkToMainCompany, ExistingUserLink,
)
from . import logic

router = APIRouter()


@router.get("/tenants", response_model=List[dict])
async def get_all_tenants(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    search: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.get_all_tenants(skip, limit, search, is_active, db, current_user)


@router.get("/tenants/{tenant_id}", response_model=dict)
async def get_tenant_details(
    tenant_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.get_tenant_details(tenant_id, db, current_user)


@router.put("/tenants/{tenant_id}/status")
async def update_tenant_status(
    tenant_id: str,
    status_data: TenantStatusUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.update_tenant_status(tenant_id, status_data, db, current_user)


@router.put("/tenants/{tenant_id}/stripe")
async def toggle_tenant_stripe(
    tenant_id: str,
    toggle_data: TenantStripeToggle,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.toggle_tenant_stripe(tenant_id, toggle_data, db, current_user)


@router.delete("/tenants/{tenant_id}")
async def delete_tenant(
    tenant_id: str,
    delete_request: TenantDeleteRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.delete_tenant(tenant_id, delete_request, db, current_user)


@router.get("/tenants/{tenant_id}/complete")
async def get_tenant_complete_details(
    tenant_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.get_tenant_complete_details(tenant_id, db, current_user)


@router.post("/tenants/{tenant_id}/users/{user_id}/reset-password")
async def reset_tenant_user_password(
    tenant_id: str,
    user_id: str,
    data: TenantUserPasswordReset,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.reset_tenant_user_password(
        tenant_id, user_id, data, request, db, current_user
    )


@router.get("/tenants/{tenant_id}/roles")
async def get_tenant_roles(
    tenant_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.get_tenant_roles(tenant_id, db, current_user)


@router.post("/tenants/{tenant_id}/users")
async def add_tenant_user(
    tenant_id: str,
    data: TenantAdminUserCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.add_tenant_user(
        tenant_id, data, request, background_tasks, db, current_user
    )


@router.get("/tenants/{tenant_id}/linked-companies")
async def get_linked_companies(
    tenant_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.get_linked_companies(tenant_id, db, current_user)


@router.post("/tenants/{tenant_id}/linked-companies")
async def create_linked_company(
    tenant_id: str,
    data: LinkedCompanyAdminCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.create_linked_company(tenant_id, data, request, db, current_user)


@router.put("/tenants/{tenant_id}/main-company")
async def link_to_main_company(
    tenant_id: str,
    data: LinkToMainCompany,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.link_to_main_company(tenant_id, data, request, db, current_user)


@router.delete("/tenants/{tenant_id}/main-company")
async def unlink_from_main_company(
    tenant_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.unlink_from_main_company(tenant_id, request, db, current_user)


@router.post("/tenants/{tenant_id}/users/link-existing")
async def link_existing_user(
    tenant_id: str,
    data: ExistingUserLink,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.link_existing_user(tenant_id, data, request, db, current_user)
