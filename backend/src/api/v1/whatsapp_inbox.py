"""WhatsApp inbox (conversations and replies), marketing broadcasts, and the
public incoming-message webhook."""

import json
import logging
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...api.dependencies import get_current_user, get_tenant_context
from ...config.database import get_db
from ...models.user_models import User
from ...models.whatsapp_messaging import WhatsAppBroadcast
from ...services import whatsapp_inbox_service as inbox

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/whatsapp", tags=["WhatsApp Inbox"])
public_router = APIRouter(prefix="/public/whatsapp", tags=["public-whatsapp"])


def _tenant_id(tenant_context: dict) -> str:
    if not tenant_context:
        raise HTTPException(status_code=400, detail="Tenant context required")
    return str(tenant_context["tenant_id"])


def _default_cc(db: Session, tenant_id: str) -> Optional[str]:
    from ...services.whatsapp_service import get_tenant_whatsapp_row

    row = get_tenant_whatsapp_row(db, tenant_id)
    return inbox.country_code_for(row.sender_number if row else None)


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------

class ReplyRequest(BaseModel):
    message: Optional[str] = Field(None, max_length=4096)
    template: Optional[str] = Field(None, max_length=255)
    language: Optional[str] = Field(None, max_length=20)
    body_params: List[str] = Field(default_factory=list, max_length=20)


class OptOutRequest(BaseModel):
    opted_out: bool


@router.get("/conversations")
def list_conversations(
    search: Optional[str] = Query(None, max_length=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    tenant_id = _tenant_id(tenant_context)
    return {
        "conversations": inbox.list_conversations(db, tenant_id, search=search),
        "unread_total": inbox.unread_total(db, tenant_id),
    }


@router.get("/conversations/unread-count")
def unread_count(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    return {"unread": inbox.unread_total(db, _tenant_id(tenant_context))}


@router.get("/conversations/{phone}")
def get_conversation(
    phone: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    tenant_id = _tenant_id(tenant_context)
    number = inbox.to_international(phone, _default_cc(db, tenant_id))
    if not number:
        raise HTTPException(status_code=400, detail="Phone number is required")
    messages = inbox.conversation_messages(db, tenant_id, number)
    last_in = inbox.last_inbound_at(db, tenant_id, number)
    match = inbox.match_contact(db, tenant_id, number)
    name = next((m.contact_name for m in reversed(messages) if m.contact_name), None) or match["name"]
    return {
        "phone": number,
        "contact_name": name,
        "lead_id": str(match["lead_id"]) if match["lead_id"] else None,
        "customer_id": str(match["customer_id"]) if match["customer_id"] else None,
        "last_inbound_at": last_in.isoformat() if last_in else None,
        "can_reply_freely": bool(last_in and datetime.utcnow() - last_in < inbox.REPLY_WINDOW),
        "opted_out": inbox.is_opted_out(db, tenant_id, number),
        "messages": [inbox.message_to_dict(m) for m in messages],
    }


@router.post("/conversations/{phone}/reply")
def reply(
    phone: str,
    body: ReplyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    """Send a message to a contact. Free text works within 24 hours of their
    last message; otherwise an approved template is needed."""
    from ...services.whatsapp_service import get_whatsapp_service

    tenant_id = _tenant_id(tenant_context)
    number = inbox.to_international(phone, _default_cc(db, tenant_id))
    if len(number) < 8:
        raise HTTPException(status_code=400, detail="Enter the phone number with its country code, e.g. +44 7700 900123")

    service = get_whatsapp_service(db, tenant_id)
    if not service.configured:
        raise HTTPException(status_code=400, detail="WhatsApp is not connected. Connect it in Settings first.")

    match = inbox.match_contact(db, tenant_id, number)
    log = {
        "user_id": current_user.id,
        "lead_id": match["lead_id"],
        "customer_id": match["customer_id"],
        "contact_name": match["name"],
    }
    template = (body.template or "").strip()
    text = (body.message or "").strip()
    if template:
        ok, provider_status, error = service.send_template_message(
            number,
            template=template,
            language=(body.language or "").strip() or service.language,
            body_params=[p for p in body.body_params],
            kind="reply",
            log=log,
        )
    elif text:
        last_in = inbox.last_inbound_at(db, tenant_id, number)
        if not last_in or datetime.utcnow() - last_in >= inbox.REPLY_WINDOW:
            raise HTTPException(
                status_code=400,
                detail=(
                    "This contact hasn't messaged you in the last 24 hours, so WhatsApp only allows "
                    "an approved template. Choose a template to start the conversation."
                ),
            )
        ok, provider_status, error = service.send_message(number, text, kind="reply", log=log)
    else:
        raise HTTPException(status_code=400, detail="Write a message or choose a template")

    if not ok:
        raise HTTPException(status_code=502, detail=error or "WhatsApp send failed")
    return {"success": True, "phone": number, "provider_status": provider_status}


@router.post("/conversations/{phone}/read")
def mark_read(
    phone: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    tenant_id = _tenant_id(tenant_context)
    return {"marked": inbox.mark_read(db, tenant_id, inbox.digits(phone))}


@router.put("/conversations/{phone}/opt-out")
def set_opt_out(
    phone: str,
    body: OptOutRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    tenant_id = _tenant_id(tenant_context)
    number = inbox.to_international(phone, _default_cc(db, tenant_id))
    inbox.set_opt_out(db, tenant_id, number, body.opted_out, source="manual")
    db.commit()
    return {"phone": number, "opted_out": body.opted_out}


# ---------------------------------------------------------------------------
# Broadcasts
# ---------------------------------------------------------------------------

AUDIENCES = ("customers", "leads", "both")


class BroadcastPreviewRequest(BaseModel):
    audience: str = "customers"


class BroadcastCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    template_name: str = Field(..., min_length=1, max_length=255)
    language: Optional[str] = Field(None, max_length=20)
    body_params: List[str] = Field(default_factory=list, max_length=20)
    audience: str = "customers"


def _check_audience(audience: str) -> str:
    if audience not in AUDIENCES:
        raise HTTPException(status_code=400, detail="Audience must be customers, leads or both")
    return audience


@router.get("/broadcasts")
def list_broadcasts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    tenant_id = _tenant_id(tenant_context)
    rows = (
        db.query(WhatsAppBroadcast)
        .filter(WhatsAppBroadcast.tenant_id == tenant_id)
        .order_by(WhatsAppBroadcast.created_at.desc())
        .limit(100)
        .all()
    )
    return {"broadcasts": [inbox.broadcast_to_dict(b) for b in rows]}


@router.post("/broadcasts/preview")
def preview_broadcast(
    body: BroadcastPreviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    tenant_id = _tenant_id(tenant_context)
    people = inbox.build_audience(db, tenant_id, _check_audience(body.audience), _default_cc(db, tenant_id))
    opted = inbox.opted_out_numbers(db, tenant_id)
    sendable = [p for p in people if p["phone"] not in opted]
    return {
        "total_with_phone": len(people),
        "opted_out": len(people) - len(sendable),
        "will_send": min(len(sendable), inbox.BROADCAST_MAX_RECIPIENTS),
        "max_recipients": inbox.BROADCAST_MAX_RECIPIENTS,
        "sample": [
            {"name": f"{p['first_name']} {p['last_name']}".strip(), "phone": p["phone"]} for p in sendable[:5]
        ],
    }


@router.post("/broadcasts")
def create_broadcast(
    body: BroadcastCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    from ...services.whatsapp_service import get_whatsapp_service

    tenant_id = _tenant_id(tenant_context)
    _check_audience(body.audience)
    if not get_whatsapp_service(db, tenant_id).configured:
        raise HTTPException(status_code=400, detail="WhatsApp is not connected. Connect it in Settings first.")
    running = (
        db.query(WhatsAppBroadcast.id)
        .filter(WhatsAppBroadcast.tenant_id == tenant_id, WhatsAppBroadcast.status.in_(["queued", "sending"]))
        .first()
    )
    if running:
        raise HTTPException(status_code=409, detail="Another broadcast is still sending. Try again when it finishes.")

    b = WhatsAppBroadcast(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        name=body.name.strip(),
        template_name=body.template_name.strip(),
        language=(body.language or "").strip() or None,
        body_params=[str(p) for p in body.body_params],
        audience=body.audience,
        status="queued",
        created_by_id=current_user.id,
        created_at=datetime.utcnow(),
    )
    db.add(b)
    db.commit()
    db.refresh(b)
    background_tasks.add_task(inbox.run_broadcast, str(b.id))
    return inbox.broadcast_to_dict(b)


@router.get("/broadcasts/{broadcast_id}")
def get_broadcast(
    broadcast_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    tenant_id = _tenant_id(tenant_context)
    try:
        bid = uuid.UUID(broadcast_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Broadcast not found")
    b = (
        db.query(WhatsAppBroadcast)
        .filter(WhatsAppBroadcast.id == bid, WhatsAppBroadcast.tenant_id == tenant_id)
        .first()
    )
    if b is None:
        raise HTTPException(status_code=404, detail="Broadcast not found")
    return inbox.broadcast_to_dict(b)


# ---------------------------------------------------------------------------
# Public webhook (BotLinkd "External Webhook")
# ---------------------------------------------------------------------------

def _settings_for_token(db: Session, token: str):
    from ...models.tenant_whatsapp_settings import TenantWhatsAppSettings

    if not token or len(token) < 20:
        return None
    return db.query(TenantWhatsAppSettings).filter(TenantWhatsAppSettings.webhook_token == token).first()


@public_router.get("/webhook/{token}")
def webhook_check(token: str, db: Session = Depends(get_db)):
    if _settings_for_token(db, token) is None:
        raise HTTPException(status_code=404, detail="Not found")
    return {"ok": True}


@public_router.post("/webhook/{token}")
async def webhook_receive(token: str, request: Request, db: Session = Depends(get_db)):
    row = _settings_for_token(db, token)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")

    raw = await request.body()
    if row.webhook_secret_encrypted:
        from ...core.secret_box import decrypt_secret

        secret = decrypt_secret(row.webhook_secret_encrypted)
        if secret and not inbox.verify_signature(secret, raw, dict(request.headers)):
            logger.warning(
                "WhatsApp webhook signature check failed for tenant %s (headers: %s)",
                row.tenant_id,
                ", ".join(sorted(h for h in request.headers.keys() if "sig" in h.lower())) or "none",
            )
            raise HTTPException(status_code=401, detail="Invalid signature")

    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    try:
        inbox.handle_inbound(db, row, payload)
    except Exception:
        logger.exception("Failed to store inbound WhatsApp message for tenant %s", row.tenant_id)
        db.rollback()
        raise HTTPException(status_code=500, detail="Could not store message")
    return {"ok": True}
