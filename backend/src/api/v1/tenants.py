
from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timedelta
import uuid
import logging


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tenants", tags=["tenants"])

from ...config.database import (
    get_db, get_plans, get_plan_by_id, create_tenant, 
    create_subscription, create_tenant_user, get_user_tenants,
    get_tenant_by_id, get_tenant_users, get_subscription_by_tenant,
    get_permissions, create_permission, get_custom_roles, create_custom_role, update_custom_role, delete_custom_role
)
from ...models.user_models import (
    Plan, PlansResponse, TenantCreate, Tenant, SubscriptionCreate,
    TenantUserCreate, TenantUsersResponse,
    SubscribeRequest, CustomRole, CustomRoleCreate, CustomRoleUpdate, Permission, UsersResponse
)
from ...models.common import TenantRole, SubscriptionStatus

# Import the ledger seeding function from services
from ...services.ledger_seeding import create_default_chart_of_accounts

from ...api.dependencies import get_current_user, get_tenant_context, require_super_admin, require_platform_permission, require_tenant_admin_or_super_admin
from ...services.rbac_service import RBACService
from ...services.stripe_service import stripe_service
from ...services.paypal_service import paypal_service
import os
from pydantic import BaseModel


class LinkedCompanyCreate(BaseModel):
    name: str

@router.get("/plans", response_model=PlansResponse)
async def get_available_plans(db: Session = Depends(get_db)):
    """Get all available subscription plans (public endpoint)"""
    plans = get_plans(db)
    return PlansResponse(plans=plans)

@router.get("/plans/admin", response_model=PlansResponse, dependencies=[Depends(require_platform_permission("billing.view"))])
async def get_available_plans_admin(db: Session = Depends(get_db)):
    """Get all available subscription plans (admin only)"""
    plans = get_plans(db)
    return PlansResponse(plans=plans)

@router.post("/subscribe", dependencies=[Depends(require_platform_permission("billing.manage"))])
async def subscribe_to_plan(
    req: SubscribeRequest,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Subscribe to a plan and create a new tenant"""
    plan_id = req.planId
    tenant_name = req.tenantName
    domain = req.domain
    # Verify plan exists
    plan = get_plan_by_id(plan_id, db)
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plan not found"
        )
    
    # Create tenant
    tenant_data = {
        "name": tenant_name,
        "domain": f"{tenant_name.lower().replace(' ', '-')}-{str(uuid.uuid4())[:8]}",
        "description": f"{tenant_name} workspace",
        "settings": {}
    }
    
    tenant = create_tenant(tenant_data, db)
    
    # Create subscription (trial for now)
    subscription_data = {
        "tenant_id": tenant.id,
        "planId": plan.id,
        "status": SubscriptionStatus.TRIAL.value,
        "startDate": datetime.utcnow(),
        "endDate": datetime.utcnow() + timedelta(days=14),  # 14-day trial
        "autoRenew": True
    }
    
    subscription = create_subscription(subscription_data, db)
    
    # Add user as owner with new RBAC system
    # First create default roles for the tenant
    default_roles = RBACService.create_default_roles(db, str(tenant.id))
    
    # Find the owner role
    owner_role = next((role for role in default_roles if role.name == "owner"), None)
    if not owner_role:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create owner role"
        )
    
    # Create tenant user with owner role
    tenant_user_data = {
        "tenant_id": tenant.id,
        "userId": current_user.id,
        "role_id": str(owner_role.id),
        "role": owner_role.name,
        "custom_permissions": [],
        "isActive": True
    }
    
    tenant_user = create_tenant_user(tenant_user_data, db)

    # Automatically seed the ledger for the new tenant
    try:
        create_default_chart_of_accounts(
            tenant_id=str(tenant.id), 
            created_by=str(current_user.id),
            db=db
        )
        logger.info(f"✅ Ledger seeded successfully for tenant: {tenant.name}")
    except Exception as e:
        logger.warning(f"⚠️ Warning: Ledger seeding failed for tenant {tenant.name}: {str(e)}")
        # Don't fail the tenant creation, but log the warning
    
    return {
        "success": True,
        "message": "Successfully subscribed to plan",
        "tenant": {
            "id": str(tenant.id),
            "name": tenant.name,
            "domain": tenant.domain
        },
        "subscription": {
            "id": str(subscription.id),
            "status": subscription.status,
            "trial_ends": subscription.endDate
        }
    }

@router.post("/create-tenant", dependencies=[Depends(get_current_user)])
async def create_tenant_from_landing(
    req: SubscribeRequest,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Create a new tenant and redirect to Stripe checkout"""
    plan_id = req.planId
    tenant_name = req.tenantName
    domain = req.domain
    
    plan = get_plan_by_id(plan_id, db)
    if not plan:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plan not found"
        )
    
    existing_tenant_users = get_user_tenants(current_user.id, db)
    for tenant_user in existing_tenant_users:
        tenant = get_tenant_by_id(str(tenant_user.tenant_id), db)
        if tenant and tenant.name.lower() == tenant_name.lower():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="You already have a tenant with this name"
            )
    
    tenant_data = {
        "name": tenant_name,
        "domain": f"{tenant_name.lower().replace(' ', '-')}-{str(uuid.uuid4())[:8]}",
        "description": f"{tenant_name} workspace",
        "stripe_required": not bool(req.testingMode),
        "settings": {
            "plan_type": plan.planType,
            "features": plan.features or [],
            "max_projects": plan.maxProjects,
            "max_users": plan.maxUsers
        }
    }
    
    tenant = create_tenant(tenant_data, db)
    
    if req.testingMode:
        subscription_data = {
            "tenant_id": tenant.id,
            "planId": plan.id,
            "status": SubscriptionStatus.ACTIVE.value,
            "startDate": datetime.utcnow(),
            "endDate": datetime.utcnow() + timedelta(days=730),
            "autoRenew": False,
            "payment_provider": "testing"
        }
    else:
        subscription_data = {
            "tenant_id": tenant.id,
            "planId": plan.id,
            "status": SubscriptionStatus.TRIAL.value,
            "startDate": datetime.utcnow(),
            "endDate": datetime.utcnow() + timedelta(days=14),
            "autoRenew": True
        }
    
    subscription = create_subscription(subscription_data, db)
    
    default_roles = RBACService.create_default_roles(db, str(tenant.id))
    
    owner_role = next((role for role in default_roles if role.name == "owner"), None)
    if not owner_role:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create owner role"
        )
    
    tenant_user_data = {
        "tenant_id": tenant.id,
        "userId": current_user.id,
        "role_id": str(owner_role.id),
        "role": owner_role.name,
        "custom_permissions": [],
        "isActive": True
    }
    
    tenant_user = create_tenant_user(tenant_user_data, db)

    try:
        create_default_chart_of_accounts(
            tenant_id=str(tenant.id), 
            created_by=str(current_user.id),
            db=db
        )
        logger.info(f"✅ Ledger seeded successfully for tenant: {tenant.name}")
    except Exception as e:
        logger.warning(f"⚠️ Warning: Ledger seeding failed for tenant {tenant.name}: {str(e)}")
    
    frontend_url = os.getenv("FRONTEND_URL", "https://biztrack.uk")
    
    if req.testingMode:
        subscription.payment_provider = "testing"
        db.commit()
        return {
            "success": True,
            "message": "Tenant created in testing mode (no payment required).",
            "checkout_url": None,
            "session_id": None,
            "payment_provider": "testing",
            "testing": True,
            "tenant": {
                "id": str(tenant.id),
                "name": tenant.name,
                "domain": tenant.domain
            }
        }

    payment_method = (req.paymentMethod or "stripe").lower()

    if payment_method == "paypal":
        if not paypal_service.is_configured():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="PayPal is not configured on the server",
            )

        try:
            paypal_plan_id = paypal_service.ensure_billing_plan(
                plan_id=str(plan.id),
                plan_name=plan.name,
                plan_price=plan.price,
                billing_cycle=plan.billingCycle,
                existing_paypal_plan_id=getattr(plan, "paypal_plan_id", None),
            )
            if paypal_plan_id != getattr(plan, "paypal_plan_id", None):
                plan.paypal_plan_id = paypal_plan_id
                db.commit()
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to prepare PayPal plan: {exc}",
            ) from exc

        success_url = f"{frontend_url}/subscription/success?provider=paypal&tenant_id={tenant.id}"
        cancel_url = f"{frontend_url}/subscription/cancel?provider=paypal"

        checkout_result = paypal_service.create_subscription(
            paypal_plan_id=paypal_plan_id,
            tenant_id=str(tenant.id),
            plan_id=str(plan.id),
            success_url=success_url,
            cancel_url=cancel_url,
        )
    else:
        success_url = f"{frontend_url}/subscription/success?session_id={{CHECKOUT_SESSION_ID}}"
        cancel_url = f"{frontend_url}/subscription/cancel?provider=stripe"

        checkout_result = stripe_service.create_checkout_session(
            plan_id=str(plan.id),
            plan_name=plan.name,
            plan_price=plan.price,
            tenant_id=str(tenant.id),
            user_email=current_user.email,
            success_url=success_url,
            cancel_url=cancel_url,
            billing_cycle=plan.billingCycle,
        )
    
    if not checkout_result.get('success'):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to create checkout session: {checkout_result.get('error')}"
        )

    subscription.payment_provider = payment_method
    if payment_method == "paypal":
        subscription.paypal_subscription_id = checkout_result.get("subscription_id")
    db.commit()
    
    return {
        "success": True,
        "message": "Tenant created. Redirecting to payment...",
        "checkout_url": checkout_result.get('url'),
        "session_id": checkout_result.get('session_id') or checkout_result.get('subscription_id'),
        "payment_provider": payment_method,
        "tenant": {
            "id": str(tenant.id),
            "name": tenant.name,
            "domain": tenant.domain
        }
    }

@router.get("/my-tenants")
async def get_my_tenants(
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Workspaces (companies) the current user can switch between.

    Only active workspaces where the user's membership is active are listed. Each
    entry says whether it is linked to (billed through) a main company.
    """
    from ...services.linked_companies import parent_tenant_id, display_name

    tenant_users = get_user_tenants(str(current_user.id), db)

    tenants = []
    names = {}
    for tenant_user in tenant_users:
        tenant = get_tenant_by_id(str(tenant_user.tenant_id), db)
        if not tenant or not tenant.isActive:
            continue
        shown = display_name(db, tenant)
        names[str(tenant.id)] = shown
        pid = parent_tenant_id(tenant)
        tenants.append({
            "id": str(tenant.id),
            "name": tenant.name,
            # What to show people: the company name from invoice settings, else the workspace name.
            "display_name": shown,
            "domain": tenant.domain,
            "role": tenant_user.role,
            "logo_url": tenant.logo_url,
            "isActive": True,
            "parent_tenant_id": pid,
            "joined_at": tenant_user.joinedAt
        })

    for t in tenants:
        pid = t.get("parent_tenant_id")
        if pid:
            if pid not in names:
                parent = get_tenant_by_id(pid, db)
                names[pid] = display_name(db, parent) if parent else None
            t["parent_name"] = names.get(pid)

    # Main companies first, each followed by its linked companies, then by name.
    def sort_key(t):
        group = t.get("parent_tenant_id") or t["id"]
        return ((names.get(group) or t["display_name"]).lower(), group, 1 if t.get("parent_tenant_id") else 0, t["display_name"].lower())

    tenants.sort(key=sort_key)
    return {"tenants": tenants}


@router.post("/companies")
async def add_linked_company(
    req: LinkedCompanyCreate,
    current_user = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    """Owner adds another company to their login, on the current company's plan.

    The new company is a separate, empty workspace (its own customers, vehicles,
    invoices, logo, invoice settings and staff). It is billed through the main
    company, so there is no checkout.
    """
    from ...services import linked_companies as lc

    current = get_tenant_by_id(tenant_context["tenant_id"], db)
    if not current:
        raise HTTPException(status_code=404, detail="Workspace not found")
    main = lc.main_company(db, current)
    if not lc.is_owner(db, main.id, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner of the main company can add companies",
        )

    tenant = lc.create_linked_company(
        db, main, req.name, owner=current_user, created_by=current_user.id
    )
    logger.info("Linked company %s created under %s by %s", tenant.id, main.id, current_user.id)
    return {
        "success": True,
        "tenant": {
            "id": str(tenant.id),
            "name": tenant.name,
            "domain": tenant.domain,
            "role": "owner",
            "logo_url": None,
            "isActive": True,
            "display_name": tenant.name,
            "parent_tenant_id": str(main.id),
            "parent_name": lc.display_name(db, main),
        },
    }


@router.delete("/companies/{company_id}")
async def remove_linked_company(
    company_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Owner removes one of their extra (linked) companies.

    The company is switched off and disappears from the company menu; its
    records are kept so the console can restore it. The main company can't be
    removed, and only an owner of both the company and its main company can do it.
    """
    from ...services import linked_companies as lc

    tenant = get_tenant_by_id(company_id, db) if _is_uuid(company_id) else None
    if not tenant:
        raise HTTPException(status_code=404, detail="Company not found")
    main = lc.main_company(db, tenant)
    if not lc.is_owner(db, tenant.id, current_user.id) or (
        str(main.id) != str(tenant.id) and not lc.is_owner(db, main.id, current_user.id)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owner of the main company can remove companies",
        )
    lc.remove_linked_company(db, tenant, current_user.id)
    try:
        from ...config.audit_models import AuditLog
        db.add(AuditLog(
            eventId=str(uuid.uuid4()),
            eventType="linked_company_removed",
            severity="medium",
            userId=current_user.id,
            tenant_id=tenant.id,
            resourceType="tenant",
            resourceId=str(tenant.id),
            action="remove_company",
            details={"main_tenant_id": str(main.id), "name": tenant.name},
            success=True,
        ))
        db.commit()
    except Exception as audit_err:
        db.rollback()
        logger.warning("Audit log for company removal failed: %s", audit_err)
    logger.info("Linked company %s removed by %s", tenant.id, current_user.id)
    return {"success": True, "main_tenant_id": str(main.id)}


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(str(value))
        return True
    except ValueError:
        return False


@router.get("/{tenant_id}")
async def get_tenant(
    tenant_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get tenant details"""
    tenant = get_tenant_by_id(tenant_id, db)
    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found"
        )
    
    # Check if user has access to this tenant
    tenant_users = get_user_tenants(str(current_user.id), db)
    user_tenant = next((tu for tu in tenant_users if str(tu.tenant_id) == tenant_id), None)
    
    if not user_tenant:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this tenant"
        )
    
    return {
        "id": str(tenant.id),
        "name": tenant.name,
        "domain": tenant.domain,
        "description": tenant.description,
        "settings": tenant.settings,
        "user_role": user_tenant.role,
        "created_at": tenant.createdAt
    }

@router.get("/{tenant_id}/users", response_model=UsersResponse)
async def get_tenant_users_list(
    tenant_id: str,
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get all users in a tenant, with their tenant role info"""
    # Verify user has access to tenant
    user_tenants = get_user_tenants(str(current_user.id), db)
    user_tenant = next((tu for tu in user_tenants if str(tu.tenant_id) == tenant_id), None)
    if not user_tenant:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to this tenant"
        )
    tenant_users = get_tenant_users(tenant_id, db)
    from ...config.database import User as DBUser
    user_ids = [tu.userId for tu in tenant_users]
    users = db.query(DBUser).filter(DBUser.id.in_(user_ids)).all() if user_ids else []
    user_id_to_role = {str(tu.userId): tu.role for tu in tenant_users}
    user_dicts = []
    for user in users:
        user_dict = {
            "userId": str(user.id),
            "userName": user.userName,
            "email": user.email,
            "firstName": user.firstName,
            "lastName": user.lastName,
            "userRole": user.userRole,  # global role only
            "tenantRole": user_id_to_role.get(str(user.id)),  # per-tenant role
            "avatar": user.avatar,
            "isActive": user.isActive,
            "permissions": []
        }
        user_dicts.append(user_dict)
    return {"users": user_dicts}

@router.get("/current/subscription")
async def get_tenant_subscription(
    x_tenant_id: Optional[str] = Header(None, alias="X-Tenant-ID"),
    current_user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get the selected workspace's subscription (the X-Tenant-ID one).

    For a linked company this is its main company's plan. Falls back to the
    user's first workspace when no header is sent (older clients).
    """
    from ...services.linked_companies import parent_tenant_id, LINKED_PROVIDER
    try:
        tenant_users = get_user_tenants(current_user.id, db)
        if not tenant_users:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not associated with any tenant"
            )

        tenant_user = None
        if x_tenant_id:
            tenant_user = next((tu for tu in tenant_users if str(tu.tenant_id) == x_tenant_id), None)
            if not tenant_user:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Access denied to this workspace"
                )
        if tenant_user is None:
            tenant_user = next((tu for tu in tenant_users if tu.isActive), None)
        if not tenant_user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No active tenant found"
            )

        tenant_id = str(tenant_user.tenant_id)
        tenant = get_tenant_by_id(tenant_id, db)
        main_id = parent_tenant_id(tenant)
        main_name = None
        billing_tenant_id = tenant_id
        if main_id:
            main = get_tenant_by_id(main_id, db)
            if main:
                billing_tenant_id = main_id
                main_name = main.name

        # Get subscription (a linked company uses its main company's)
        subscription = get_subscription_by_tenant(billing_tenant_id, db)
        if not subscription:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No subscription found for tenant"
            )

        if billing_tenant_id != tenant_id:
            # Keep the linked company's own plan row in step with the main company's.
            own = get_subscription_by_tenant(tenant_id, db)
            if own and own.payment_provider == LINKED_PROVIDER and own.planId != subscription.planId:
                own.planId = subscription.planId
                db.commit()

        # Get plan details
        plan = subscription.plan
        if not plan:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Plan information not found"
            )
        
        return {
            "success": True,
            "linked_to": {"id": billing_tenant_id, "name": main_name} if main_name else None,
            "subscription": {
                "id": str(subscription.id),
                "status": subscription.status,
                "startDate": subscription.startDate,
                "endDate": subscription.endDate,
                "plan": {
                    "id": str(plan.id),
                    "name": plan.name,
                    "planType": plan.planType,
                    "price": plan.price,
                    "billingCycle": plan.billingCycle,
                    "maxProjects": plan.maxProjects,
                    "maxUsers": plan.maxUsers,
                    "features": plan.features
                }
            }
        }
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error getting tenant subscription: {str(e)}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to get subscription information"
        )