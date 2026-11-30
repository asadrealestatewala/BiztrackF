"""Platform console mailbox (hello@biztrack.uk): inbox, threads, send/reply, and
the public Resend inbound webhook."""

import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from .....api.dependencies import get_current_user
from .....config.database import get_db
from .....models.platform_mail import PlatformMailMessage as M
from .....services import platform_mail_service as svc
from ..http_common import require_super_admin

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mail")
public_router = APIRouter(prefix="/public/mail", tags=["public-mail"])

PERMISSION = "mail.manage"
FOLDERS = ("inbox", "sent", "starred", "archived", "trash")


def _guard(current_user) -> None:
    require_super_admin(current_user, PERMISSION)


class AttachmentIn(BaseModel):
    filename: str = Field(..., max_length=255)
    content_type: Optional[str] = Field(None, max_length=255)
    content: str  # base64


class SendRequest(BaseModel):
    to: List[str] = Field(default_factory=list)
    cc: List[str] = Field(default_factory=list)
    subject: str = Field("", max_length=998)
    text: str = Field("", max_length=200_000)
    thread_id: Optional[str] = None
    reply_to_message_id: Optional[str] = None
    attachments: List[AttachmentIn] = Field(default_factory=list, max_length=10)


class ThreadFlags(BaseModel):
    is_read: Optional[bool] = None
    is_starred: Optional[bool] = None
    is_archived: Optional[bool] = None
    is_trashed: Optional[bool] = None


def _live(q):
    return q.filter(M.deleted_at.is_(None))


def _thread_ids_for_folder(db: Session, folder: str):
    base = db.query(M.thread_id)
    if folder == "trash":
        return base.filter(M.deleted_at.isnot(None)).group_by(M.thread_id)
    base = base.filter(M.deleted_at.is_(None))
    if folder == "inbox":
        base = base.filter(M.direction == "in", M.is_archived.is_(False))
    elif folder == "sent":
        base = base.filter(M.direction == "out")
    elif folder == "starred":
        base = base.filter(M.is_starred.is_(True))
    elif folder == "archived":
        base = base.filter(M.is_archived.is_(True))
    return base.group_by(M.thread_id)


def _summaries(db: Session, thread_ids: List[Any], folder: str) -> List[Dict[str, Any]]:
    if not thread_ids:
        return []
    q = db.query(M).filter(M.thread_id.in_(thread_ids))
    q = q.filter(M.deleted_at.isnot(None)) if folder == "trash" else _live(q)
    rows = q.order_by(M.created_at.asc()).all()
    grouped: Dict[Any, List[M]] = {}
    for r in rows:
        grouped.setdefault(r.thread_id, []).append(r)
    out = []
    for tid, msgs in grouped.items():
        last = msgs[-1]
        first_in = next((m for m in msgs if m.direction == "in"), None)
        # Show who the conversation is with: the sender of the first inbound message,
        # or the first recipient when only outbound messages exist.
        if first_in:
            who = first_in.from_name or first_in.from_email
            who_email = first_in.from_email
        else:
            first = msgs[0].to_emails[0] if msgs[0].to_emails else {}
            who = first.get("name") or first.get("email") or "(no recipient)"
            who_email = first.get("email")
        out.append({
            "thread_id": str(tid),
            "subject": msgs[0].subject,
            "snippet": last.snippet,
            "with_name": who,
            "with_email": who_email,
            "last_direction": last.direction,
            "last_at": last.created_at.isoformat() if last.created_at else None,
            "count": len(msgs),
            "unread": sum(1 for m in msgs if m.direction == "in" and not m.is_read),
            "starred": any(m.is_starred for m in msgs),
            "archived": all(m.is_archived for m in msgs),
            "has_attachments": any(m.attachments for m in msgs),
        })
    out.sort(key=lambda t: t["last_at"] or "", reverse=True)
    return out


def _webhook_url() -> str:
    import os

    base = (os.getenv("PUBLIC_API_URL") or "").strip().rstrip("/")
    if not base:
        from .....services.invoice_share import get_share_base_url

        base = get_share_base_url() + "/api"
    return f"{base}/public/mail/resend-webhook"


@router.get("/config")
def mail_config(current_user=Depends(get_current_user)):
    _guard(current_user)
    return {
        "mailbox": svc.mailbox_address(),
        "sending_ready": bool(svc.api_key()),
        "receiving_ready": bool(svc.webhook_secret() and svc.api_key()),
        "webhook_url": _webhook_url(),
    }


@router.get("/counts")
def mail_counts(db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    _guard(current_user)
    unread_threads = (
        db.query(func.count(func.distinct(M.thread_id)))
        .filter(M.deleted_at.is_(None), M.direction == "in", M.is_read.is_(False), M.is_archived.is_(False))
        .scalar()
        or 0
    )
    return {"inbox_unread": int(unread_threads)}


@router.get("/threads")
def list_threads(
    folder: str = Query("inbox"),
    search: Optional[str] = Query(None, max_length=100),
    limit: int = Query(40, ge=1, le=100),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _guard(current_user)
    if folder not in FOLDERS:
        raise HTTPException(status_code=400, detail="Unknown folder")
    ids_q = _thread_ids_for_folder(db, folder)
    if search and search.strip():
        like = f"%{search.strip().lower()}%"
        match = (
            db.query(M.thread_id)
            .filter(
                func.lower(M.subject).like(like)
                | func.lower(M.from_email).like(like)
                | func.lower(func.coalesce(M.from_name, "")).like(like)
                | func.lower(func.coalesce(M.snippet, "")).like(like)
                | func.lower(func.coalesce(M.text_body, "")).like(like)
            )
            .subquery()
        )
        ids_q = ids_q.filter(M.thread_id.in_(db.query(match.c.thread_id)))
    latest = (
        ids_q.with_entities(M.thread_id, func.max(M.created_at).label("last"))
        .order_by(func.max(M.created_at).desc())
        .offset(offset)
        .limit(limit + 1)
        .all()
    )
    has_more = len(latest) > limit
    ids = [r[0] for r in latest[:limit]]
    return {"threads": _summaries(db, ids, folder), "has_more": has_more}


@router.get("/threads/{thread_id}")
def get_thread(thread_id: str, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    _guard(current_user)
    tid = _uuid(thread_id)
    msgs = db.query(M).filter(M.thread_id == tid).order_by(M.created_at.asc()).all()
    if not msgs:
        raise HTTPException(status_code=404, detail="Conversation not found")
    changed = False
    for m in msgs:
        if m.direction == "in" and not m.is_read:
            m.is_read = True
            changed = True
    if changed:
        db.commit()
    return {
        "thread_id": str(tid),
        "subject": msgs[0].subject,
        "starred": any(m.is_starred for m in msgs),
        "archived": all(m.is_archived for m in msgs),
        "trashed": all(m.deleted_at is not None for m in msgs),
        "messages": [svc.serialize_message(m, full=True) for m in msgs],
    }


@router.put("/threads/{thread_id}")
def update_thread(
    thread_id: str,
    flags: ThreadFlags,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    _guard(current_user)
    tid = _uuid(thread_id)
    q = db.query(M).filter(M.thread_id == tid)
    if q.count() == 0:
        raise HTTPException(status_code=404, detail="Conversation not found")
    values: Dict[Any, Any] = {}
    if flags.is_starred is not None:
        values[M.is_starred] = flags.is_starred
    if flags.is_archived is not None:
        values[M.is_archived] = flags.is_archived
    if flags.is_trashed is not None:
        values[M.deleted_at] = datetime.utcnow() if flags.is_trashed else None
    if flags.is_read is not None:
        if flags.is_read:
            q.filter(M.direction == "in").update({M.is_read: True}, synchronize_session=False)
        else:
            last_in = (
                q.filter(M.direction == "in").order_by(M.created_at.desc()).first()
            )
            if last_in:
                last_in.is_read = False
    if values:
        q.update(values, synchronize_session=False)
    db.commit()
    return {"ok": True}


@router.delete("/threads/{thread_id}")
def delete_thread_forever(thread_id: str, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    """Permanently delete a conversation. Only conversations already in Trash."""
    _guard(current_user)
    tid = _uuid(thread_id)
    q = db.query(M).filter(M.thread_id == tid)
    msgs = q.all()
    if not msgs:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if any(m.deleted_at is None for m in msgs):
        raise HTTPException(status_code=400, detail="Move the conversation to Trash first")
    q.delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


@router.post("/send")
def send_mail(body: SendRequest, db: Session = Depends(get_db), current_user=Depends(get_current_user)):
    _guard(current_user)
    try:
        msg = svc.send_message(
            db,
            sender_user=current_user,
            to=body.to,
            cc=body.cc,
            subject=body.subject,
            text=body.text,
            thread_id=body.thread_id,
            reply_to_message_id=body.reply_to_message_id,
            attachments=[a.model_dump() for a in body.attachments],
        )
    except svc.MailError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc))
    return svc.serialize_message(msg, full=True)


@router.get("/messages/{message_id}/attachments/{index}")
def download_attachment(
    message_id: str, index: int, db: Session = Depends(get_db), current_user=Depends(get_current_user)
):
    _guard(current_user)
    msg = db.query(M).filter(M.id == _uuid(message_id)).first()
    atts = (msg.attachments or []) if msg else []
    if not msg or index < 0 or index >= len(atts):
        raise HTTPException(status_code=404, detail="Attachment not found")
    att = atts[index]
    if msg.direction != "in" or not att.get("id") or not msg.provider_id:
        raise HTTPException(status_code=404, detail="This attachment is not available to download")
    try:
        file = svc.download_received_attachment(msg.provider_id, att["id"])
    except svc.MailError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    filename = (file["filename"] or "attachment").replace('"', "")
    return Response(
        content=file["content"],
        media_type=file["content_type"],
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(status_code=404, detail="Not found")


# ---------------------------------------------------------------------------
# Public: Resend inbound webhook (verified with the Svix signature)
# ---------------------------------------------------------------------------

@public_router.post("/resend-webhook")
async def resend_webhook(request: Request, db: Session = Depends(get_db)):
    secret = svc.webhook_secret()
    if not secret:
        raise HTTPException(status_code=503, detail="Mail receiving is not configured")
    raw = await request.body()
    if not svc.verify_webhook(secret, raw, dict(request.headers)):
        logger.warning("Resend webhook rejected: bad signature")
        raise HTTPException(status_code=401, detail="Invalid signature")
    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON")
    try:
        svc.handle_received_event(db, payload)
    except svc.MailError as exc:
        # 500 makes Resend retry later.
        logger.error("Could not store received email: %s", exc)
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not fetch the email")
    except Exception:
        logger.exception("Could not store received email")
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not store the email")
    return {"ok": True}
