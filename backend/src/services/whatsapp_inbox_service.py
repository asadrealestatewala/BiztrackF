"""Workspace WhatsApp inbox: message log, incoming webhook, replies,
marketing broadcasts and opt-outs."""

import hashlib
import hmac
import base64
import logging
import re
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models.whatsapp_messaging import WhatsAppBroadcast, WhatsAppMessage, WhatsAppOptOut

logger = logging.getLogger(__name__)

# Meta lets a business send free-form text only within 24 hours of the
# customer's last message. Outside it, an approved template is required.
REPLY_WINDOW = timedelta(hours=24)

OPT_OUT_WORDS = {"stop", "unsubscribe", "stop all", "opt out", "optout", "cancel marketing"}
OPT_IN_WORDS = {"start", "subscribe", "unstop"}

BROADCAST_MAX_RECIPIENTS = 2000
BROADCAST_SEND_DELAY_SECONDS = 0.25

# Country calling codes recognised when turning a local number (07...) into
# international format using the workspace's own WhatsApp number.
_KNOWN_COUNTRY_CODES = ["971", "966", "974", "353", "92", "91", "44", "61", "1"]


# ---------------------------------------------------------------------------
# Phone helpers
# ---------------------------------------------------------------------------

def digits(phone: Optional[str]) -> str:
    return re.sub(r"\D", "", str(phone or ""))


def country_code_for(sender_number: Optional[str]) -> Optional[str]:
    value = digits(sender_number)
    if str(sender_number or "").strip().startswith("00"):
        value = value[2:]
    for code in _KNOWN_COUNTRY_CODES:
        if value.startswith(code) and len(value) > len(code) + 6:
            return code
    return None


def to_international(phone: Optional[str], default_country_code: Optional[str] = None) -> str:
    """Digits-only international number, e.g. '07700 900123' -> '447700900123'."""
    raw = str(phone or "").strip()
    value = digits(raw)
    if not value:
        return ""
    if raw.startswith("00"):
        return value[2:]
    if raw.startswith("+"):
        return value
    if value.startswith("0") and default_country_code:
        return default_country_code + value.lstrip("0")
    return value


def _tail(phone: str) -> str:
    value = digits(phone)
    return value[-10:] if len(value) >= 10 else value


# ---------------------------------------------------------------------------
# Contact matching
# ---------------------------------------------------------------------------

def _digits_sql(column):
    return func.regexp_replace(func.coalesce(column, ""), "[^0-9]", "", "g")


def match_contact(db: Session, tenant_id: str, phone: str) -> Dict[str, Any]:
    """Find the lead or customer this phone number belongs to."""
    from ..models.crm import Customer, Lead

    tail = _tail(phone)
    result: Dict[str, Any] = {"lead_id": None, "customer_id": None, "name": None, "assigned_to_id": None}
    if len(tail) < 7:
        return result
    pattern = f"%{tail}"
    try:
        customer = (
            db.query(Customer)
            .filter(
                Customer.tenant_id == tenant_id,
                or_(_digits_sql(Customer.phone).like(pattern), _digits_sql(Customer.mobile).like(pattern)),
            )
            .order_by(Customer.createdAt.desc())
            .first()
        )
        if customer:
            result["customer_id"] = customer.id
            result["name"] = f"{customer.firstName or ''} {customer.lastName or ''}".strip() or None
        lead = (
            db.query(Lead)
            .filter(
                Lead.tenant_id == tenant_id,
                or_(
                    _digits_sql(Lead.phone).like(pattern),
                    _digits_sql(Lead.workPhone).like(pattern),
                    _digits_sql(Lead.homePhone).like(pattern),
                ),
            )
            .order_by(Lead.createdAt.desc())
            .first()
        )
        if lead:
            result["lead_id"] = lead.id
            result["assigned_to_id"] = lead.assignedToId
            if not result["name"]:
                result["name"] = f"{lead.firstName or ''} {lead.lastName or ''}".strip() or None
    except Exception as exc:
        logger.warning("WhatsApp contact match failed for tenant %s: %s", tenant_id, exc)
        db.rollback()
    return result


# ---------------------------------------------------------------------------
# Message log
# ---------------------------------------------------------------------------

def record_outbound(
    tenant_id: str,
    phone: str,
    *,
    body: Optional[str],
    message_type: str = "text",
    template_name: Optional[str] = None,
    kind: str = "notification",
    success: bool = True,
    error: Optional[str] = None,
    lead_id=None,
    customer_id=None,
    broadcast_id=None,
    user_id=None,
    contact_name: Optional[str] = None,
) -> None:
    """Record a sent message. Uses its own DB session so it never touches the
    caller's transaction."""
    from ..config.database_config import SessionLocal

    number = digits(phone)
    if not number:
        return
    db = SessionLocal()
    try:
        if lead_id is None and customer_id is None:
            match = match_contact(db, tenant_id, number)
            lead_id, customer_id = match["lead_id"], match["customer_id"]
            contact_name = contact_name or match["name"]
        db.add(
            WhatsAppMessage(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                direction="out",
                phone=number,
                contact_name=contact_name,
                body=body,
                message_type=message_type,
                template_name=template_name,
                kind=kind,
                status="sent" if success else "failed",
                error=None if success else (error or "Send failed")[:2000],
                lead_id=lead_id,
                customer_id=customer_id,
                broadcast_id=broadcast_id,
                user_id=user_id,
                created_at=datetime.utcnow(),
            )
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.warning("Could not record outbound WhatsApp message: %s", exc)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# Opt-outs
# ---------------------------------------------------------------------------

def is_opted_out(db: Session, tenant_id: str, phone: str) -> bool:
    number = digits(phone)
    return (
        db.query(WhatsAppOptOut.id)
        .filter(WhatsAppOptOut.tenant_id == tenant_id, WhatsAppOptOut.phone == number)
        .first()
        is not None
    )


def opted_out_numbers(db: Session, tenant_id: str) -> set:
    rows = db.query(WhatsAppOptOut.phone).filter(WhatsAppOptOut.tenant_id == tenant_id).all()
    return {r[0] for r in rows}


def set_opt_out(db: Session, tenant_id: str, phone: str, opted_out: bool, source: str = "manual") -> None:
    number = digits(phone)
    if not number:
        return
    existing = (
        db.query(WhatsAppOptOut)
        .filter(WhatsAppOptOut.tenant_id == tenant_id, WhatsAppOptOut.phone == number)
        .first()
    )
    if opted_out and existing is None:
        db.add(WhatsAppOptOut(id=uuid.uuid4(), tenant_id=tenant_id, phone=number, source=source))
    elif not opted_out and existing is not None:
        db.delete(existing)


# ---------------------------------------------------------------------------
# Incoming webhook
# ---------------------------------------------------------------------------

SIGNATURE_HEADERS = (
    "x-botlinkd-signature",
    "x-signature",
    "x-webhook-signature",
    "x-hub-signature-256",
    "x-signature-sha256",
)


def verify_signature(secret: str, raw_body: bytes, headers: Dict[str, str]) -> bool:
    """Check a BotLinkd HMAC-SHA256 signature in any of the usual headers.

    BotLinkd does not document the header name, so the common names are
    accepted, with or without a 'sha256=' prefix, as hex or base64.
    """
    digest = hmac.new(secret.encode(), raw_body, hashlib.sha256).digest()
    expected = {digest.hex(), base64.b64encode(digest).decode()}
    lowered = {k.lower(): v for k, v in headers.items()}
    for name in SIGNATURE_HEADERS:
        value = (lowered.get(name) or "").strip()
        if not value:
            continue
        if value.lower().startswith("sha256="):
            value = value[7:]
        if any(hmac.compare_digest(value, candidate) for candidate in expected) or any(
            hmac.compare_digest(value.lower(), candidate) for candidate in expected
        ):
            return True
    return False


def parse_inbound(payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pull sender, text and ids out of a BotLinkd 'message.received' event."""
    if not isinstance(payload, dict):
        return None
    event = str(payload.get("event") or "message.received")
    if event not in ("message.received", "message"):
        return None
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    message = data.get("message") if isinstance(data.get("message"), dict) else {}
    sender = data.get("sender") if isinstance(data.get("sender"), dict) else {}
    phone = digits(sender.get("wa_id") or sender.get("phone") or data.get("from") or payload.get("from"))
    if not phone:
        return None
    msg_type = str(message.get("type") or "text")
    text = message.get("text")
    if isinstance(text, dict):
        text = text.get("body")
    if not text and msg_type != "text":
        caption = message.get("caption")
        text = f"[{msg_type}]" + (f" {caption}" if caption else "")
    event_id = payload.get("event_id") or message.get("id") or data.get("id")
    return {
        "phone": phone,
        "name": (sender.get("name") or "").strip() or None,
        "text": str(text or "").strip(),
        "type": "text" if msg_type == "text" else "media" if msg_type in ("image", "video", "audio", "document", "sticker") else "other",
        "event_id": str(event_id)[:255] if event_id else None,
    }


def handle_inbound(db: Session, settings_row, payload: Dict[str, Any]) -> Optional[WhatsAppMessage]:
    """Store an incoming message for the workspace that owns ``settings_row``."""
    parsed = parse_inbound(payload)
    if parsed is None:
        return None
    tenant_id = settings_row.tenant_id

    if parsed["event_id"]:
        dup = (
            db.query(WhatsAppMessage.id)
            .filter(WhatsAppMessage.tenant_id == tenant_id, WhatsAppMessage.provider_event_id == parsed["event_id"])
            .first()
        )
        if dup:
            return None

    match = match_contact(db, str(tenant_id), parsed["phone"])
    row = WhatsAppMessage(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        direction="in",
        phone=parsed["phone"],
        contact_name=parsed["name"] or match["name"],
        body=parsed["text"],
        message_type=parsed["type"],
        kind="inbound",
        status="received",
        lead_id=match["lead_id"],
        customer_id=match["customer_id"],
        provider_event_id=parsed["event_id"],
        created_at=datetime.utcnow(),
    )
    db.add(row)

    keyword = parsed["text"].strip().lower()
    if keyword in OPT_OUT_WORDS:
        set_opt_out(db, str(tenant_id), parsed["phone"], True, source="keyword")
    elif keyword in OPT_IN_WORDS:
        set_opt_out(db, str(tenant_id), parsed["phone"], False, source="keyword")

    settings_row.last_inbound_at = datetime.utcnow()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    db.refresh(row)

    _notify_inbound(db, str(tenant_id), row, match.get("assigned_to_id"))
    return row


def _notify_inbound(db: Session, tenant_id: str, row: WhatsAppMessage, assigned_to_id=None) -> None:
    try:
        from ..config.notification_models import NotificationCategory
        from .notification_service import NotificationService
        from .rbac_service import RBACService

        user_ids = set(RBACService.get_owner_user_ids(db, tenant_id))
        if assigned_to_id:
            user_ids.add(str(assigned_to_id))
        if not user_ids:
            return
        who = row.contact_name or f"+{row.phone}"
        preview = (row.body or "").strip()
        if len(preview) > 120:
            preview = preview[:117] + "..."
        NotificationService(db).create_bulk_notifications(
            tenant_id,
            list(user_ids),
            title=f"WhatsApp from {who}",
            message=preview or "New WhatsApp message",
            category=NotificationCategory.CRM,
            action_url=f"/whatsapp?phone={row.phone}",
            notification_data={"type": "whatsapp_inbound", "phone": row.phone},
        )
    except Exception as exc:
        logger.warning("Could not notify about inbound WhatsApp for tenant %s: %s", tenant_id, exc)


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------

def message_to_dict(m: WhatsAppMessage) -> Dict[str, Any]:
    return {
        "id": str(m.id),
        "direction": m.direction,
        "phone": m.phone,
        "contact_name": m.contact_name,
        "body": m.body,
        "message_type": m.message_type,
        "template_name": m.template_name,
        "kind": m.kind,
        "status": m.status,
        "error": m.error,
        "lead_id": str(m.lead_id) if m.lead_id else None,
        "customer_id": str(m.customer_id) if m.customer_id else None,
        "broadcast_id": str(m.broadcast_id) if m.broadcast_id else None,
        "read_at": m.read_at.isoformat() if m.read_at else None,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }


def list_conversations(db: Session, tenant_id: str, search: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    base = db.query(WhatsAppMessage).filter(WhatsAppMessage.tenant_id == tenant_id)
    if search:
        term = f"%{search.strip()}%"
        number = digits(search)
        conditions = [WhatsAppMessage.contact_name.ilike(term), WhatsAppMessage.body.ilike(term)]
        if number:
            conditions.append(WhatsAppMessage.phone.like(f"%{number}%"))
        base = base.filter(or_(*conditions))

    latest = (
        base.distinct(WhatsAppMessage.phone)
        .order_by(WhatsAppMessage.phone, WhatsAppMessage.created_at.desc())
        .subquery()
    )
    rows = db.query(latest).order_by(latest.c.created_at.desc()).limit(limit).all()
    phones = [r.phone for r in rows]
    if not phones:
        return []

    unread = dict(
        db.query(WhatsAppMessage.phone, func.count(WhatsAppMessage.id))
        .filter(
            WhatsAppMessage.tenant_id == tenant_id,
            WhatsAppMessage.phone.in_(phones),
            WhatsAppMessage.direction == "in",
            WhatsAppMessage.read_at.is_(None),
        )
        .group_by(WhatsAppMessage.phone)
        .all()
    )
    last_in = dict(
        db.query(WhatsAppMessage.phone, func.max(WhatsAppMessage.created_at))
        .filter(
            WhatsAppMessage.tenant_id == tenant_id,
            WhatsAppMessage.phone.in_(phones),
            WhatsAppMessage.direction == "in",
        )
        .group_by(WhatsAppMessage.phone)
        .all()
    )
    names = dict(
        db.query(WhatsAppMessage.phone, func.max(WhatsAppMessage.contact_name))
        .filter(WhatsAppMessage.tenant_id == tenant_id, WhatsAppMessage.phone.in_(phones))
        .group_by(WhatsAppMessage.phone)
        .all()
    )
    links = {}
    for phone, lead_id, customer_id in (
        db.query(WhatsAppMessage.phone, func.max(func.cast(WhatsAppMessage.lead_id, _text_type())),
                 func.max(func.cast(WhatsAppMessage.customer_id, _text_type())))
        .filter(WhatsAppMessage.tenant_id == tenant_id, WhatsAppMessage.phone.in_(phones))
        .group_by(WhatsAppMessage.phone)
        .all()
    ):
        links[phone] = (lead_id, customer_id)
    opted = opted_out_numbers(db, tenant_id)

    now = datetime.utcnow()
    result = []
    for r in rows:
        last_inbound = last_in.get(r.phone)
        result.append(
            {
                "phone": r.phone,
                "contact_name": r.contact_name or names.get(r.phone),
                "last_message": r.body,
                "last_direction": r.direction,
                "last_status": r.status,
                "last_at": r.created_at.isoformat() if r.created_at else None,
                "unread": unread.get(r.phone, 0),
                "last_inbound_at": last_inbound.isoformat() if last_inbound else None,
                "can_reply_freely": bool(last_inbound and now - last_inbound < REPLY_WINDOW),
                "lead_id": links.get(r.phone, (None, None))[0],
                "customer_id": links.get(r.phone, (None, None))[1],
                "opted_out": r.phone in opted,
            }
        )
    return result


def _text_type():
    from sqlalchemy import Text

    return Text


def conversation_messages(db: Session, tenant_id: str, phone: str, limit: int = 300) -> List[WhatsAppMessage]:
    rows = (
        db.query(WhatsAppMessage)
        .filter(WhatsAppMessage.tenant_id == tenant_id, WhatsAppMessage.phone == digits(phone))
        .order_by(WhatsAppMessage.created_at.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(rows))


def last_inbound_at(db: Session, tenant_id: str, phone: str) -> Optional[datetime]:
    return (
        db.query(func.max(WhatsAppMessage.created_at))
        .filter(
            WhatsAppMessage.tenant_id == tenant_id,
            WhatsAppMessage.phone == digits(phone),
            WhatsAppMessage.direction == "in",
        )
        .scalar()
    )


def mark_read(db: Session, tenant_id: str, phone: str) -> int:
    count = (
        db.query(WhatsAppMessage)
        .filter(
            WhatsAppMessage.tenant_id == tenant_id,
            WhatsAppMessage.phone == digits(phone),
            WhatsAppMessage.direction == "in",
            WhatsAppMessage.read_at.is_(None),
        )
        .update({WhatsAppMessage.read_at: datetime.utcnow()}, synchronize_session=False)
    )
    db.commit()
    return count


def unread_total(db: Session, tenant_id: str) -> int:
    return (
        db.query(func.count(WhatsAppMessage.id))
        .filter(
            WhatsAppMessage.tenant_id == tenant_id,
            WhatsAppMessage.direction == "in",
            WhatsAppMessage.read_at.is_(None),
        )
        .scalar()
        or 0
    )


# ---------------------------------------------------------------------------
# Broadcasts
# ---------------------------------------------------------------------------

PLACEHOLDERS = ("first_name", "last_name", "name", "company")


def build_audience(db: Session, tenant_id: str, audience: str, default_cc: Optional[str]) -> List[Dict[str, Any]]:
    """Contacts with a phone number, de-duplicated by number."""
    from ..models.crm import Customer, Lead

    seen = set()
    people: List[Dict[str, Any]] = []

    def add(phone_values: Iterable[Optional[str]], first, last, company, lead_id=None, customer_id=None):
        for value in phone_values:
            number = to_international(value, default_cc)
            if len(number) < 8:
                continue
            if number in seen:
                return
            seen.add(number)
            people.append(
                {
                    "phone": number,
                    "first_name": (first or "").strip(),
                    "last_name": (last or "").strip(),
                    "company": (company or "").strip(),
                    "lead_id": lead_id,
                    "customer_id": customer_id,
                }
            )
            return

    if audience in ("customers", "both"):
        customers = (
            db.query(Customer)
            .filter(
                Customer.tenant_id == tenant_id,
                or_(Customer.customerStatus.is_(None), Customer.customerStatus != "blocked"),
            )
            .order_by(Customer.createdAt.asc())
            .all()
        )
        for c in customers:
            add([c.mobile, c.phone], c.firstName, c.lastName, None, customer_id=c.id)
    if audience in ("leads", "both"):
        leads = db.query(Lead).filter(Lead.tenant_id == tenant_id).order_by(Lead.createdAt.asc()).all()
        for lead in leads:
            add([lead.phone, lead.workPhone, lead.homePhone], lead.firstName, lead.lastName, lead.company, lead_id=lead.id)
    return people


def fill_params(params: List[str], person: Dict[str, Any]) -> List[str]:
    name = f"{person.get('first_name', '')} {person.get('last_name', '')}".strip()
    values = {
        "first_name": person.get("first_name") or "there",
        "last_name": person.get("last_name") or "",
        "name": name or "there",
        "company": person.get("company") or "",
    }
    out = []
    for p in params or []:
        text = str(p or "")
        for key, value in values.items():
            text = text.replace("{" + key + "}", value)
        out.append(text)
    return out


def broadcast_to_dict(b: WhatsAppBroadcast) -> Dict[str, Any]:
    return {
        "id": str(b.id),
        "name": b.name,
        "template_name": b.template_name,
        "language": b.language,
        "body_params": b.body_params or [],
        "audience": b.audience,
        "status": b.status,
        "total_recipients": b.total_recipients,
        "sent_count": b.sent_count,
        "failed_count": b.failed_count,
        "skipped_count": b.skipped_count,
        "error": b.error,
        "created_at": b.created_at.isoformat() if b.created_at else None,
        "started_at": b.started_at.isoformat() if b.started_at else None,
        "completed_at": b.completed_at.isoformat() if b.completed_at else None,
    }


def run_broadcast(broadcast_id: str) -> None:
    """Send a queued broadcast. Runs in the background with its own session."""
    from ..config.database_config import SessionLocal
    from .whatsapp_service import get_tenant_whatsapp_row, get_whatsapp_service

    db = SessionLocal()
    try:
        b = db.query(WhatsAppBroadcast).filter(WhatsAppBroadcast.id == broadcast_id).first()
        if b is None or b.status not in ("queued",):
            return
        tenant_id = str(b.tenant_id)
        b.status = "sending"
        b.started_at = datetime.utcnow()
        db.commit()

        service = get_whatsapp_service(db, tenant_id)
        if not service.configured:
            b.status = "failed"
            b.error = "WhatsApp is not connected for this workspace."
            b.completed_at = datetime.utcnow()
            db.commit()
            return

        row = get_tenant_whatsapp_row(db, tenant_id)
        default_cc = country_code_for(row.sender_number if row else None)
        people = build_audience(db, tenant_id, b.audience, default_cc)[:BROADCAST_MAX_RECIPIENTS]
        opted = opted_out_numbers(db, tenant_id)
        b.total_recipients = len(people)
        db.commit()

        language = b.language or service.language
        for index, person in enumerate(people):
            if person["phone"] in opted:
                b.skipped_count += 1
            else:
                params = fill_params(b.body_params or [], person)
                ok, _, _ = service.send_template_message(
                    person["phone"],
                    template=b.template_name,
                    language=language,
                    body_params=params,
                    kind="broadcast",
                    log={
                        "broadcast_id": b.id,
                        "lead_id": person.get("lead_id"),
                        "customer_id": person.get("customer_id"),
                        "user_id": b.created_by_id,
                        "contact_name": f"{person['first_name']} {person['last_name']}".strip() or None,
                    },
                )
                if ok:
                    b.sent_count += 1
                else:
                    b.failed_count += 1
                time.sleep(BROADCAST_SEND_DELAY_SECONDS)
            if index % 10 == 9:
                db.commit()

        b.status = "completed"
        b.completed_at = datetime.utcnow()
        db.commit()
    except Exception as exc:
        logger.exception("WhatsApp broadcast %s failed", broadcast_id)
        db.rollback()
        try:
            b = db.query(WhatsAppBroadcast).filter(WhatsAppBroadcast.id == broadcast_id).first()
            if b is not None:
                b.status = "failed"
                b.error = str(exc)[:1000]
                b.completed_at = datetime.utcnow()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()
