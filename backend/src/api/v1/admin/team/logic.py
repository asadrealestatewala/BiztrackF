import re
import secrets
import string
import uuid
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from .....config.audit_models import AuditLog
from .....core.auth import get_password_hash
from .....core.platform_roles import OWNER, PLATFORM_ROLES, permission_list, platform_role_of
from .....models.platform import User
from ..http_common import require_super_admin
from .schemas import TeamMemberCreate, TeamMemberUpdate

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _staff_query(db: Session):
    return db.query(User).filter(User.userRole == "super_admin", User.tenant_id.is_(None))


def _serialize(user: User) -> dict:
    return {
        "id": str(user.id),
        "email": user.email,
        "userName": user.userName,
        "firstName": user.firstName,
        "lastName": user.lastName,
        "platformRole": platform_role_of(user),
        "isActive": bool(user.isActive),
        "lastLogin": user.lastLogin.isoformat() if user.lastLogin else None,
        "createdAt": user.createdAt.isoformat() if user.createdAt else None,
    }


def _audit(db, request, current_user, action, target: User, details=None):
    db.add(
        AuditLog(
            eventId=str(uuid.uuid4()),
            eventType=f"platform_team_{action}",
            severity="high",
            userId=current_user.id,
            resourceType="platform_team_member",
            resourceId=str(target.id),
            action=action,
            details={"target_email": target.email, **(details or {})},
            ipAddress=request.client.host if request and request.client else None,
            userAgent=request.headers.get("user-agent") if request else None,
            success=True,
        )
    )


def _active_owner_count(db: Session) -> int:
    return sum(
        1 for u in _staff_query(db).filter(User.isActive == True).all()  # noqa: E712
        if platform_role_of(u) == OWNER
    )


def _generate_password(length: int = 14) -> str:
    alphabet = string.ascii_letters + string.digits
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(c.islower() for c in pw) and any(c.isupper() for c in pw) and any(c.isdigit() for c in pw):
            return pw


def _check_role(role: str) -> str:
    role = (role or "").lower()
    if role not in PLATFORM_ROLES:
        raise HTTPException(status_code=400, detail="Unknown role")
    return role


async def my_access(current_user):
    require_super_admin(current_user, "tenants.view")
    return {"platformRole": platform_role_of(current_user), "permissions": permission_list(current_user)}


async def list_team(db: Session, current_user):
    require_super_admin(current_user, "team.manage")
    members = _staff_query(db).order_by(User.createdAt).all()
    return {
        "members": [_serialize(m) for m in members],
        "roles": [
            {"id": rid, "label": r["label"], "description": r["description"]}
            for rid, r in PLATFORM_ROLES.items()
        ],
    }


async def add_member(data: TeamMemberCreate, request, db: Session, current_user):
    require_super_admin(current_user, "team.manage")
    role = _check_role(data.platformRole)
    email = (data.email or "").strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(status_code=400, detail="Enter a valid email address")
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=400, detail="That email is already registered")

    password = data.password or _generate_password()
    if len(password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters")

    base = re.sub(r"[^a-z0-9._-]", "", email.split("@")[0]) or "staff"
    username, n = base, 1
    while db.query(User).filter(User.userName == username).first():
        n += 1
        username = f"{base}{n}"

    user = User(
        id=uuid.uuid4(),
        tenant_id=None,
        userName=username,
        email=email,
        firstName=(data.firstName or "").strip() or None,
        lastName=(data.lastName or "").strip() or None,
        hashedPassword=get_password_hash(password),
        userRole="super_admin",
        platformRole=role,
        isActive=True,
    )
    db.add(user)
    db.flush()
    _audit(db, request, current_user, "added", user, {"platform_role": role, "password_generated": not data.password})
    db.commit()
    return {
        "success": True,
        "member": _serialize(user),
        "password": None if data.password else password,
    }


async def update_member(member_id: str, data: TeamMemberUpdate, request, db: Session, current_user):
    require_super_admin(current_user, "team.manage")
    try:
        uid = uuid.UUID(member_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid id")
    user = _staff_query(db).filter(User.id == uid).first()
    if not user:
        raise HTTPException(status_code=404, detail="Team member not found")

    is_self = user.id == current_user.id
    was_owner = platform_role_of(user) == OWNER and bool(user.isActive)
    changes = {}

    new_role = _check_role(data.platformRole) if data.platformRole is not None else None
    new_active = data.isActive

    losing_owner = was_owner and (
        (new_role is not None and new_role != OWNER) or (new_active is False)
    )
    if losing_owner:
        if is_self:
            raise HTTPException(status_code=400, detail="You can't remove your own owner access")
        if _active_owner_count(db) <= 1:
            raise HTTPException(status_code=400, detail="There must be at least one active platform owner")

    if new_role is not None and new_role != platform_role_of(user):
        changes["platform_role"] = {"from": platform_role_of(user), "to": new_role}
        user.platformRole = new_role
    if new_active is not None and new_active != bool(user.isActive):
        changes["is_active"] = new_active
        user.isActive = new_active
    if data.firstName is not None:
        user.firstName = data.firstName.strip() or None
    if data.lastName is not None:
        user.lastName = data.lastName.strip() or None
    user.updatedAt = datetime.utcnow()

    if changes:
        _audit(db, request, current_user, "updated", user, changes)
    db.commit()
    return {"success": True, "member": _serialize(user)}


async def reset_member_password(member_id: str, request, db: Session, current_user):
    require_super_admin(current_user, "team.manage")
    try:
        uid = uuid.UUID(member_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid id")
    user = _staff_query(db).filter(User.id == uid).first()
    if not user:
        raise HTTPException(status_code=404, detail="Team member not found")
    password = _generate_password()
    user.hashedPassword = get_password_hash(password)
    user.updatedAt = datetime.utcnow()
    _audit(db, request, current_user, "password_reset", user)
    db.commit()
    return {"success": True, "email": user.email, "password": password}
