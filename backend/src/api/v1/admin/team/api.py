from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from .....config.database import get_db
from .....api.dependencies import get_current_user
from .schemas import TeamMemberCreate, TeamMemberUpdate
from . import logic

router = APIRouter(prefix="/team")


@router.get("/me")
async def my_access(current_user=Depends(get_current_user)):
    return await logic.my_access(current_user)


@router.get("")
async def list_team(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    return await logic.list_team(db, current_user)


@router.post("")
async def add_member(
    data: TeamMemberCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.add_member(data, request, db, current_user)


@router.put("/{member_id}")
async def update_member(
    member_id: str,
    data: TeamMemberUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.update_member(member_id, data, request, db, current_user)


@router.post("/{member_id}/reset-password")
async def reset_member_password(
    member_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    return await logic.reset_member_password(member_id, request, db, current_user)
