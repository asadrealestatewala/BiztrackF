from typing import Optional

from pydantic import BaseModel


class TeamMemberCreate(BaseModel):
    email: str
    firstName: Optional[str] = None
    lastName: Optional[str] = None
    platformRole: str
    # Leave empty to have a random temporary password generated.
    password: Optional[str] = None


class TeamMemberUpdate(BaseModel):
    platformRole: Optional[str] = None
    isActive: Optional[bool] = None
    firstName: Optional[str] = None
    lastName: Optional[str] = None
