from fastapi import HTTPException, status

from ....core.platform_roles import has_permission
from .shared import is_super_admin


def require_super_admin(current_user, permission=None):
    """Allow platform staff. With no permission named, only the platform owner passes."""
    if not is_super_admin(current_user) or not has_permission(current_user, permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your platform role does not allow this action"
        )
