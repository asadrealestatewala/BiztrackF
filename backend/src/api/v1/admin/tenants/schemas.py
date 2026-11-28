from typing import Optional

from pydantic import BaseModel


class TenantStatusUpdate(BaseModel):
    is_active: bool


class TenantStripeToggle(BaseModel):
    stripe_required: bool


class TenantDeleteRequest(BaseModel):
    deleteAllData: bool = False


class TenantUserPasswordReset(BaseModel):
    # Leave empty to have a random temporary password generated.
    new_password: Optional[str] = None


class TenantAdminUserCreate(BaseModel):
    email: str
    userName: Optional[str] = None
    firstName: Optional[str] = None
    lastName: Optional[str] = None
    role_id: str
    # Leave empty to have a random temporary password generated.
    password: Optional[str] = None
