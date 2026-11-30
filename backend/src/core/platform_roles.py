"""Roles for platform (console) staff.

Platform staff are users with userRole == "super_admin" and no tenant. Their
platformRole decides what they may do. An empty platformRole on a super_admin
means "owner", so every account that existed before this feature keeps full access.
"""
from typing import Dict, FrozenSet, List, Optional

OWNER = "owner"
BILLING = "billing"
SUPPORT = "support"

PLATFORM_ROLES: Dict[str, Dict] = {
    OWNER: {
        "label": "Platform owner",
        "description": "Full access, including adding and removing team members.",
        "permissions": frozenset({
            "tenants.view", "tenants.manage", "tenants.delete", "tenants.users",
            "billing.view", "billing.manage", "team.manage", "mail.manage",
        }),
    },
    BILLING: {
        "label": "Billing",
        "description": "Manages plans and subscriptions. Can view tenants.",
        "permissions": frozenset({"tenants.view", "billing.view", "billing.manage"}),
    },
    SUPPORT: {
        "label": "Customer support",
        "description": "Views tenants, resets tenant user passwords and handles the hello@ mailbox. No billing or team changes.",
        "permissions": frozenset({"tenants.view", "tenants.users", "billing.view", "mail.manage"}),
    },
}


def platform_role_of(user) -> Optional[str]:
    """Role of a platform staff member, or None if the user is not platform staff."""
    if getattr(user, "userRole", None) != "super_admin":
        return None
    role = (getattr(user, "platformRole", None) or OWNER).lower()
    return role if role in PLATFORM_ROLES else None


def permissions_for(user) -> FrozenSet[str]:
    role = platform_role_of(user)
    return PLATFORM_ROLES[role]["permissions"] if role else frozenset()


def has_permission(user, permission: Optional[str]) -> bool:
    perms = permissions_for(user)
    if permission is None:  # no permission named: owner only
        return platform_role_of(user) == OWNER
    return permission in perms


def permission_list(user) -> List[str]:
    return sorted(permissions_for(user))
