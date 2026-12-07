import secrets
import string
import uuid
from datetime import datetime
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from .....models.platform import Tenant as TenantModel, User, Subscription, Plan
from .....models.rbac import TenantUser, Role
from .....models.crm import Customer
from .....models.invoices import Invoice
from .....models.projects import Project
from .....config.audit_models import AuditLog
from .....core.auth import get_password_hash
from ..http_common import require_super_admin
from .schemas import TenantStatusUpdate, TenantDeleteRequest, TenantStripeToggle, TenantUserPasswordReset, TenantAdminUserCreate


async def toggle_tenant_stripe(
    tenant_id: str,
    toggle_data: TenantStripeToggle,
    db: Session,
    current_user,
):
    require_super_admin(current_user, 'billing.manage')

    try:
        tenant = db.query(TenantModel).filter(TenantModel.id == tenant_id).first()
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found"
            )

        tenant.stripe_required = toggle_data.stripe_required
        tenant.updatedAt = datetime.utcnow()
        db.commit()

        return {
            "success": True,
            "message": (
                "Stripe/payment required. Users must pay to access."
                if toggle_data.stripe_required
                else "Testing mode enabled. Users can log in with just credentials (no Stripe)."
            ),
            "tenant": {
                "id": str(tenant.id),
                "name": tenant.name,
                "stripe_required": tenant.stripe_required,
                "isActive": tenant.isActive
            }
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error updating tenant stripe setting: {str(e)}"
        )


async def get_all_tenants(
    skip: int,
    limit: int,
    search: Optional[str],
    is_active: Optional[bool],
    db: Session,
    current_user,
):
    require_super_admin(current_user, 'tenants.view')

    try:
        query = db.query(TenantModel)

        if search:
            query = query.filter(
                TenantModel.name.ilike(f"%{search}%") |
                TenantModel.domain.ilike(f"%{search}%") |
                TenantModel.description.ilike(f"%{search}%")
            )

        if is_active is not None:
            query = query.filter(TenantModel.isActive == is_active)

        total = query.count()

        tenants = query.offset(skip).limit(limit).all()

        tenant_data = []
        for tenant in tenants:
            subscription = db.query(Subscription).filter(
                Subscription.tenant_id == tenant.id
            ).first()

            user_count = db.query(TenantUser).filter(
                TenantUser.tenant_id == tenant.id,
                TenantUser.isActive == True
            ).count()

            plan_info = None
            if subscription:
                plan = db.query(Plan).filter(Plan.id == subscription.planId).first()
                if plan:
                    plan_info = {
                        "id": str(plan.id),
                        "name": plan.name,
                        "planType": plan.planType,
                        "price": plan.price,
                        "billingCycle": plan.billingCycle
                    }

            tenant_data.append({
                "id": str(tenant.id),
                "name": tenant.name,
                "domain": tenant.domain,
                "description": tenant.description,
                "isActive": tenant.isActive,
                "stripe_required": getattr(tenant, "stripe_required", True),
                "createdAt": tenant.createdAt,
                "updatedAt": tenant.updatedAt,
                "settings": tenant.settings,
                "userCount": user_count,
                "subscription": {
                    "id": str(subscription.id) if subscription else None,
                    "isActive": subscription.isActive if subscription else False,
                "status": subscription.status if subscription else None,
                    "startDate": subscription.startDate if subscription else None,
                    "endDate": subscription.endDate if subscription else None,
                    "plan": plan_info
                } if subscription else None
            })

        return tenant_data

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error fetching tenants: {str(e)}"
        )


async def get_tenant_details(
    tenant_id: str,
    db: Session,
    current_user,
):
    require_super_admin(current_user, 'tenants.view')

    try:
        tenant = db.query(TenantModel).filter(TenantModel.id == tenant_id).first()
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found"
            )

        subscription = db.query(Subscription).filter(
            Subscription.tenant_id == tenant.id
        ).first()

        plan_info = None
        if subscription:
            plan = db.query(Plan).filter(Plan.id == subscription.planId).first()
            if plan:
                plan_info = {
                    "id": str(plan.id),
                    "name": plan.name,
                    "description": plan.description,
                    "planType": plan.planType,
                    "price": plan.price,
                    "billingCycle": plan.billingCycle,
                    "maxProjects": plan.maxProjects,
                    "maxUsers": plan.maxUsers,
                    "features": plan.features,
                    "modules": plan.modules if hasattr(plan, 'modules') else []
                }

        tenant_users = db.query(TenantUser).filter(
            TenantUser.tenant_id == tenant.id
        ).all()

        user_data = []
        for tenant_user in tenant_users:
            user = db.query(User).filter(User.id == tenant_user.userId).first()
            if user:
                user_data.append({
                    "id": str(user.id),
                    "userName": user.userName,
                    "email": user.email,
                    "firstName": user.firstName,
                    "lastName": user.lastName,
                    "userRole": user.userRole,
                    "isActive": user.isActive,
                    "createdAt": user.createdAt,
                    "lastLogin": user.lastLogin,
                    "tenantRole": tenant_user.role,
                    "tenantPermissions": tenant_user.permissions
                })

        stats = {
            "totalUsers": len(user_data),
            "activeUsers": len([u for u in user_data if u["isActive"]]),
            "totalProjects": 0,
            "totalCustomers": 0,
            "totalInvoices": 0,
            "storageUsed": 0,
            "lastActivity": tenant.updatedAt
        }

        return {
            "tenant": {
                "id": str(tenant.id),
                "name": tenant.name,
                "domain": tenant.domain,
                "description": tenant.description,
                "isActive": tenant.isActive,
                "stripe_required": getattr(tenant, "stripe_required", True),
                "createdAt": tenant.createdAt,
                "updatedAt": tenant.updatedAt,
                "settings": tenant.settings
            },
            "subscription": {
                "id": str(subscription.id) if subscription else None,
                "isActive": subscription.isActive if subscription else False,
                "status": subscription.status if subscription else None,
                "startDate": subscription.startDate if subscription else None,
                "endDate": subscription.endDate if subscription else None,
                "plan": plan_info
            } if subscription else None,
            "users": user_data,
            "statistics": stats
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error fetching tenant details: {str(e)}"
        )


async def update_tenant_status(
    tenant_id: str,
    status_data: TenantStatusUpdate,
    db: Session,
    current_user,
):
    require_super_admin(current_user, 'tenants.manage')

    try:
        tenant = db.query(TenantModel).filter(TenantModel.id == tenant_id).first()
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found"
            )

        tenant.isActive = status_data.is_active
        tenant.updatedAt = datetime.utcnow()
        db.commit()

        return {
            "success": True,
            "message": f"Tenant {'activated' if status_data.is_active else 'deactivated'} successfully",
            "tenant": {
                "id": str(tenant.id),
                "name": tenant.name,
                "isActive": tenant.isActive
            }
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error updating tenant status: {str(e)}"
        )


async def delete_tenant(
    tenant_id: str,
    delete_request: TenantDeleteRequest,
    db: Session,
    current_user,
):
    require_super_admin(current_user)

    try:
        tenant = db.query(TenantModel).filter(TenantModel.id == tenant_id).first()
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found"
            )

        tenant_name = tenant.name

        if delete_request.deleteAllData:
            try:
                tenant_users = db.query(TenantUser).filter(TenantUser.tenant_id == tenant_id).all()
                user_ids = [str(tu.userId) for tu in tenant_users]

                db.execute(text("DELETE FROM tenant_users WHERE tenant_id = :tenant_id"), {"tenant_id": tenant_id})
                db.commit()

                rbac_tables = ["roles", "custom_roles"]
                for table in rbac_tables:
                    try:
                        db.execute(text(f"DELETE FROM {table} WHERE tenant_id = :tenant_id"), {"tenant_id": tenant_id})
                        db.commit()
                    except Exception as e:
                        print(f"Warning: Could not delete from {table}: {e}")
                        db.rollback()

                core_tables = [
                    "payments", "invoices", "projects", "customers", "leads",
                    "chart_of_accounts",
                    "journal_entries", "ledger_transactions", "financial_periods",
                    "budgets", "quality_checks", "audit_logs"
                ]

                for table in core_tables:
                    try:
                        db.execute(text(f"DELETE FROM {table} WHERE tenant_id = :tenant_id"), {"tenant_id": tenant_id})
                        db.commit()
                    except Exception as e:
                        print(f"Warning: Could not delete from {table}: {e}")
                        db.rollback()
                        continue

                for user_id in user_ids:
                    try:
                        other_tenants_count = db.execute(
                            text("SELECT COUNT(*) FROM tenant_users WHERE \"userId\" = :user_id"),
                            {"user_id": user_id}
                        ).scalar()

                        if other_tenants_count == 0:
                            user_ref_tables = [
                                "chart_of_accounts", "journal_entries", "ledger_transactions",
                                "quality_checks", "financial_periods", "budgets"
                            ]

                            for table in user_ref_tables:
                                try:
                                    db.execute(text(f"DELETE FROM {table} WHERE created_by = :user_id"), {"user_id": user_id})
                                except Exception as e:
                                    print(f"Warning: Could not delete user references from {table}: {e}")

                            db.execute(text("DELETE FROM users WHERE id = :user_id"), {"user_id": user_id})
                            db.commit()
                    except Exception as e:
                        print(f"Warning: Could not delete user {user_id}: {e}")
                        db.rollback()
                        continue

                try:
                    db.execute(text("DELETE FROM subscriptions WHERE tenant_id = :tenant_id"), {"tenant_id": tenant_id})
                    db.commit()
                except Exception as e:
                    print(f"Warning: Could not delete subscription: {e}")
                    db.rollback()

            except Exception as e:
                print(f"Error during tenant data deletion: {e}")
                db.rollback()

        db.query(TenantModel).filter(TenantModel.id == tenant_id).delete()
        db.commit()

        return {
            "success": True,
            "message": f"Tenant '{tenant_name}' {'and all its data' if delete_request.deleteAllData else ''} deleted successfully"
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error deleting tenant: {str(e)}"
        )


async def get_tenant_complete_details(
    tenant_id: str,
    db: Session,
    current_user,
):
    require_super_admin(current_user, 'tenants.view')

    try:
        tenant = db.query(TenantModel).filter(TenantModel.id == tenant_id).first()
        if not tenant:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Tenant not found"
            )

        subscription = db.query(Subscription).filter(
            Subscription.tenant_id == tenant.id
        ).first()

        plan_info = None
        if subscription:
            plan = db.query(Plan).filter(Plan.id == subscription.planId).first()
            if plan:
                plan_info = {
                    "id": str(plan.id),
                    "name": plan.name,
                    "description": plan.description,
                    "planType": plan.planType,
                    "price": plan.price,
                    "billingCycle": plan.billingCycle,
                    "maxProjects": plan.maxProjects,
                    "maxUsers": plan.maxUsers,
                    "features": plan.features,
                    "modules": plan.modules if hasattr(plan, 'modules') else []
                }

        tenant_users = db.query(TenantUser).filter(
            TenantUser.tenant_id == tenant.id
        ).all()

        user_data = []
        for tenant_user in tenant_users:
            user = db.query(User).filter(User.id == tenant_user.userId).first()
            if user:
                user_data.append({
                    "id": str(user.id),
                    "userName": user.userName,
                    "email": user.email,
                    "firstName": user.firstName,
                    "lastName": user.lastName,
                    "userRole": user.userRole,
                    "isActive": user.isActive,
                    "createdAt": user.createdAt,
                    "lastLogin": user.lastLogin,
                    "tenantUserActive": tenant_user.isActive
                })

        invoices = db.query(Invoice).filter(Invoice.tenant_id == tenant.id).all()
        invoice_data = []
        for invoice in invoices:
            invoice_data.append({
                "id": str(invoice.id),
                "invoiceNumber": invoice.invoiceNumber,
                "customerName": invoice.customerName,
                "customerEmail": invoice.customerEmail,
                "total": invoice.total,
                "status": invoice.status,
                "issueDate": invoice.issueDate,
                "dueDate": invoice.dueDate,
                "createdAt": invoice.createdAt
            })

        projects = db.query(Project).filter(Project.tenant_id == tenant.id).all()
        project_data = []
        for project in projects:
            project_data.append({
                "id": str(project.id),
                "name": project.name,
                "description": project.description,
                "status": project.status,
                "startDate": project.startDate,
                "endDate": project.endDate,
                "createdAt": project.createdAt
            })

        customers = db.query(Customer).filter(Customer.tenant_id == tenant.id).all()
        customer_data = []
        for customer in customers:
            customer_data.append({
                "id": str(customer.id),
                "customerId": customer.customerId,
                "name": f"{customer.firstName} {customer.lastName}",
                "email": customer.email,
                "phone": customer.phone,
                "mobile": customer.mobile,
                "customerType": customer.customerType,
                "customerStatus": customer.customerStatus,
                "createdAt": customer.createdAt
            })

        total_users = len(user_data)
        active_users = len([u for u in user_data if u["isActive"]])
        total_projects = len(project_data)
        total_customers = len(customer_data)
        total_invoices = len(invoice_data)

        total_invoice_value = sum(invoice["total"] for invoice in invoice_data)

        last_activities = []
        if user_data:
            last_activities.extend([u["lastLogin"] for u in user_data if u["lastLogin"]])
        if invoice_data:
            last_activities.extend([i["createdAt"] for i in invoice_data])
        if project_data:
            last_activities.extend([p["createdAt"] for p in project_data])
        if customer_data:
            last_activities.extend([c["createdAt"] for c in customer_data])

        last_activity = max(last_activities) if last_activities else tenant.createdAt

        return {
            "tenant": {
                "id": str(tenant.id),
                "name": tenant.name,
                "domain": tenant.domain,
                "description": tenant.description,
                "isActive": tenant.isActive,
                "stripe_required": getattr(tenant, "stripe_required", True),
                "createdAt": tenant.createdAt,
                "updatedAt": tenant.updatedAt,
                "settings": tenant.settings
            },
            "subscription": {
                "id": str(subscription.id) if subscription else None,
                "isActive": subscription.isActive if subscription else False,
                "status": subscription.status if subscription else None,
                "startDate": subscription.startDate if subscription else None,
                "endDate": subscription.endDate if subscription else None,
                "plan": plan_info
            } if subscription else None,
            "users": user_data,
            "invoices": invoice_data,
            "projects": project_data,
            "customers": customer_data,
            "statistics": {
                "totalUsers": total_users,
                "activeUsers": active_users,
                "totalProjects": total_projects,
                "totalCustomers": total_customers,
                "totalInvoices": total_invoices,
                "totalInvoiceValue": total_invoice_value,
                "lastActivity": last_activity
            }
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error fetching complete tenant details: {str(e)}"
        )


def _generate_temporary_password(length: int = 14) -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


async def reset_tenant_user_password(
    tenant_id: str,
    user_id: str,
    data: TenantUserPasswordReset,
    request,
    db: Session,
    current_user,
):
    """Console owner sets (or generates) a new password for a tenant user.

    Passwords are stored hashed, so the existing one can never be shown.
    The new password is returned once and never stored in plain text or logged.
    """
    require_super_admin(current_user, 'tenants.users')

    try:
        tenant_uuid = uuid.UUID(tenant_id)
        user_uuid = uuid.UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid id")

    member = (
        db.query(TenantUser)
        .filter(TenantUser.tenant_id == tenant_uuid, TenantUser.userId == user_uuid)
        .first()
    )
    user = db.query(User).filter(User.id == user_uuid).first() if member else None
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found in this tenant")

    if user.userRole == "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Console owner accounts can't be reset from here",
        )

    generated = not data.new_password
    new_password = data.new_password or _generate_temporary_password()
    if len(new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters",
        )

    user.hashedPassword = get_password_hash(new_password)
    user.updatedAt = datetime.utcnow()
    db.add(
        AuditLog(
            eventId=str(uuid.uuid4()),
            eventType="admin_password_reset",
            severity="high",
            userId=current_user.id,
            tenant_id=tenant_uuid,
            resourceType="user",
            resourceId=str(user_uuid),
            action="reset_password",
            details={
                "target_email": user.email,
                "password_generated": generated,
            },
            ipAddress=request.client.host if request and request.client else None,
            userAgent=request.headers.get("user-agent") if request else None,
            success=True,
        )
    )
    db.commit()

    return {
        "success": True,
        "message": "Password reset. Share the new password with the user securely.",
        "email": user.email,
        "newPassword": new_password,
    }


def _parse_tenant(tenant_id: str, db: Session):
    try:
        tenant_uuid = uuid.UUID(tenant_id)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid id")
    tenant = db.query(TenantModel).filter(TenantModel.id == tenant_uuid).first()
    if not tenant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return tenant_uuid


async def get_tenant_roles(tenant_id: str, db: Session, current_user):
    """Roles the console owner can give a new user. Owner (full tenant access) is listed first."""
    require_super_admin(current_user, 'tenants.users')
    tenant_uuid = _parse_tenant(tenant_id, db)
    roles = (
        db.query(Role)
        .filter(Role.tenant_id == tenant_uuid, Role.isActive == True)
        .order_by(Role.display_name)
        .all()
    )
    roles.sort(key=lambda r: 0 if r.name == "owner" else 1)
    return [
        {
            "id": str(r.id),
            "name": r.name,
            "displayName": "Owner (full access to this business)"
            if r.name == "owner"
            else (r.display_name or r.name),
        }
        for r in roles
    ]


async def add_tenant_user(
    tenant_id: str,
    data: TenantAdminUserCreate,
    request,
    background_tasks,
    db: Session,
    current_user,
):
    """Console owner creates a new user inside a tenant."""
    from ...rbac.tenant_users.logic import create_user_for_tenant
    from .....models.user_models import UserCreate

    require_super_admin(current_user, 'tenants.users')
    tenant_uuid = _parse_tenant(tenant_id, db)

    email = (data.email or "").strip().lower()
    if not email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email is required")
    generated = not data.password
    password = data.password or _generate_temporary_password()
    if len(password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be at least 8 characters",
        )

    try:
        user_create = UserCreate(
            userName=(data.userName or "").strip() or email.split("@")[0],
            email=email,
            firstName=(data.firstName or "").strip() or None,
            lastName=(data.lastName or "").strip() or None,
            password=password,
        )
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Enter a valid email address")

    created = create_user_for_tenant(
        db,
        str(tenant_uuid),
        user_create,
        data.role_id,
        current_user,
        background_tasks,
        allow_owner=True,
    )

    db.add(
        AuditLog(
            eventId=str(uuid.uuid4()),
            eventType="admin_user_created",
            severity="medium",
            userId=current_user.id,
            tenant_id=tenant_uuid,
            resourceType="user",
            resourceId=str(created.userId),
            action="create_user",
            details={"target_email": email, "role_id": data.role_id, "password_generated": generated},
            ipAddress=request.client.host if request and request.client else None,
            userAgent=request.headers.get("user-agent") if request else None,
            success=True,
        )
    )
    db.commit()

    return {
        "success": True,
        "userId": created.userId,
        "email": email,
        "password": password if generated else None,
    }


# ---------------------------------------------------------------------------
# Linked companies (one owner, several separately registered businesses)
# ---------------------------------------------------------------------------

def _tenant_or_404(tenant_id: str, db: Session) -> TenantModel:
    tenant_uuid = _parse_tenant(tenant_id, db)
    return db.query(TenantModel).filter(TenantModel.id == tenant_uuid).first()


def _company_summary(t: TenantModel) -> dict:
    return {
        "id": str(t.id),
        "name": t.name,
        "domain": t.domain,
        "isActive": bool(t.isActive),
        "logo_url": t.logo_url,
    }


def _audit(db: Session, request, current_user, tenant_id, action: str, details: dict):
    db.add(
        AuditLog(
            eventId=str(uuid.uuid4()),
            eventType=f"admin_{action}",
            severity="medium",
            userId=current_user.id,
            tenant_id=tenant_id,
            resourceType="tenant",
            resourceId=str(tenant_id),
            action=action,
            details=details,
            ipAddress=request.client.host if request and request.client else None,
            userAgent=request.headers.get("user-agent") if request else None,
            success=True,
        )
    )
    db.commit()


async def get_linked_companies(tenant_id: str, db: Session, current_user):
    from .....services import linked_companies as lc

    require_super_admin(current_user, 'tenants.view')
    tenant = _tenant_or_404(tenant_id, db)
    main = lc.main_company(db, tenant)
    owners = (
        db.query(User)
        .join(TenantUser, TenantUser.userId == User.id)
        .filter(TenantUser.tenant_id == main.id, TenantUser.isActive == True, TenantUser.role == "owner")
        .all()
    )
    return {
        "is_linked": str(main.id) != str(tenant.id),
        "main": _company_summary(main),
        "linked": [_company_summary(t) for t in lc.linked_companies(db, main)],
        "owners": [
            {"id": str(u.id), "email": u.email, "name": " ".join(filter(None, [u.firstName, u.lastName])) or u.userName}
            for u in owners
        ],
        "max_linked": lc.max_linked_companies(),
    }


async def create_linked_company(tenant_id: str, data, request, db: Session, current_user):
    from .....services import linked_companies as lc

    require_super_admin(current_user, 'tenants.manage')
    tenant = _tenant_or_404(tenant_id, db)
    main = lc.main_company(db, tenant)

    if data.owner_user_id:
        try:
            owner_uuid = uuid.UUID(data.owner_user_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid owner")
        if not lc.is_owner(db, main.id, owner_uuid):
            raise HTTPException(status_code=400, detail="That login isn't an owner of the main company")
        owner = db.query(User).filter(User.id == owner_uuid).first()
    else:
        owner = lc.first_owner(db, main.id)
    if not owner:
        raise HTTPException(status_code=400, detail="The main company has no owner login to give the new company to")

    new_tenant = lc.create_linked_company(db, main, data.name, owner=owner, created_by=current_user.id)
    _audit(db, request, current_user, new_tenant.id, "linked_company_created",
           {"main_tenant_id": str(main.id), "owner_user_id": str(owner.id), "name": new_tenant.name})
    return {"success": True, "tenant": _company_summary(new_tenant), "main": _company_summary(main)}


async def link_to_main_company(tenant_id: str, data, request, db: Session, current_user):
    from .....services import linked_companies as lc

    require_super_admin(current_user, 'billing.manage')
    tenant = _tenant_or_404(tenant_id, db)
    main = _tenant_or_404(data.main_tenant_id, db)
    if lc.parent_tenant_id(tenant):
        raise HTTPException(status_code=400, detail="This company is already linked. Unlink it first.")
    lc.link_existing_company(db, tenant, main)
    _audit(db, request, current_user, tenant.id, "company_linked", {"main_tenant_id": str(main.id)})
    return {"success": True, "tenant": _company_summary(tenant), "main": _company_summary(main)}


async def unlink_from_main_company(tenant_id: str, request, db: Session, current_user):
    from .....services import linked_companies as lc

    require_super_admin(current_user, 'billing.manage')
    tenant = _tenant_or_404(tenant_id, db)
    previous = lc.parent_tenant_id(tenant)
    lc.unlink_company(db, tenant)
    _audit(db, request, current_user, tenant.id, "company_unlinked", {"previous_main_tenant_id": previous})
    return {"success": True, "tenant": _company_summary(tenant)}


async def link_existing_user(tenant_id: str, data, request, db: Session, current_user):
    """Give an existing BizTrack login access to this workspace, so one login can switch between companies."""
    require_super_admin(current_user, 'tenants.users')
    tenant_uuid = _parse_tenant(tenant_id, db)

    email = (data.email or "").strip().lower()
    user = db.query(User).filter(User.email.ilike(email)).first() if email else None
    if not user:
        raise HTTPException(status_code=404, detail="No BizTrack login uses that email")
    if user.userRole == "super_admin":
        raise HTTPException(status_code=400, detail="Console staff logins can't be added to a workspace")
    if not user.isActive:
        raise HTTPException(status_code=400, detail="That login is deactivated")

    try:
        role_uuid = uuid.UUID(data.role_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid role")
    role = db.query(Role).filter(Role.id == role_uuid, Role.tenant_id == tenant_uuid, Role.isActive == True).first()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found in this workspace")

    existing = db.query(TenantUser).filter(TenantUser.tenant_id == tenant_uuid, TenantUser.userId == user.id).first()
    if existing and existing.isActive:
        raise HTTPException(status_code=400, detail="That login already has access to this workspace")
    if existing:
        existing.isActive = True
        existing.role_id = role.id
        existing.role = role.name
    else:
        db.add(
            TenantUser(
                tenant_id=tenant_uuid,
                userId=user.id,
                role_id=role.id,
                role=role.name,
                custom_permissions=[],
                isActive=True,
                invitedBy=current_user.id,
                joinedAt=datetime.utcnow(),
            )
        )
    db.commit()
    _audit(db, request, current_user, tenant_uuid, "user_linked", {"target_email": email, "role": role.name})
    return {"success": True, "userId": str(user.id), "email": user.email, "role": role.name}
