"""Platform mailbox (hello@biztrack.uk): receiving via Resend's inbound webhook,
sending and replying through Resend's HTTPS API, and threading."""

import base64
import hashlib
import hmac
import logging
import os
import re
import time
import uuid
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses, parseaddr
from html import unescape
from typing import Any, Dict, List, Optional

import requests
from sqlalchemy.orm import Session

from ..models.platform_mail import PlatformMailMessage

logger = logging.getLogger(__name__)

RESEND_API = "https://api.resend.com"
DEFAULT_MAILBOX = "hello@biztrack.uk"
MAX_ATTACHMENT_BYTES = 7 * 1024 * 1024
WEBHOOK_TOLERANCE_SECONDS = 5 * 60

_PREFIX_RE = re.compile(r"^\s*((re|fw|fwd|aw|sv)\s*:\s*)+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")


class MailError(Exception):
    """Raised with a message that is safe to show to console staff."""


def api_key() -> str:
    return os.getenv("RESEND_API_KEY", "").strip()


def mailbox_address() -> str:
    return (os.getenv("PLATFORM_MAILBOX_ADDRESS") or os.getenv("FROM_EMAIL") or DEFAULT_MAILBOX).strip().lower()


def mailbox_name() -> str:
    return os.getenv("PLATFORM_MAILBOX_NAME", "BizTrack")


def webhook_secret() -> str:
    return os.getenv("RESEND_WEBHOOK_SECRET", "").strip()


def _headers() -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {api_key()}",
        "Content-Type": "application/json",
        "User-Agent": "biztrack-backend/1.0",
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def subject_key(subject: str) -> str:
    return _PREFIX_RE.sub("", subject or "").strip().lower()[:998]


def parse_address(value: str) -> Dict[str, Optional[str]]:
    name, addr = parseaddr(value or "")
    return {"email": (addr or "").strip().lower(), "name": name or None}


def parse_address_list(values: Any) -> List[Dict[str, Optional[str]]]:
    if not values:
        return []
    if isinstance(values, str):
        values = [values]
    out = []
    for name, addr in getaddresses([str(v) for v in values]):
        if addr:
            out.append({"email": addr.strip().lower(), "name": name or None})
    return out


def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match((value or "").strip()))


def html_to_text(html: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", html or "")
    text = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    text = unescape(text)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def make_snippet(text: Optional[str], html: Optional[str]) -> str:
    base = text or html_to_text(html or "")
    return re.sub(r"\s+", " ", base).strip()[:200]


def escape_html(text: str) -> str:
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def text_to_html(text: str) -> str:
    body = escape_html(text).replace("\r\n", "\n").replace("\n", "<br>")
    return f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.5;color:#111">{body}</div>'


def serialize_message(m: PlatformMailMessage, full: bool = False) -> Dict[str, Any]:
    data = {
        "id": str(m.id),
        "thread_id": str(m.thread_id),
        "direction": m.direction,
        "from_email": m.from_email,
        "from_name": m.from_name,
        "to": m.to_emails or [],
        "cc": m.cc_emails or [],
        "subject": m.subject,
        "snippet": m.snippet,
        "status": m.status,
        "error": m.error,
        "attachments": m.attachments or [],
        "is_read": bool(m.is_read),
        "sent_by_name": m.sent_by_name,
        "created_at": m.created_at.isoformat() if m.created_at else None,
    }
    if full:
        data["text_body"] = m.text_body
        data["html_body"] = m.html_body
    return data


# ---------------------------------------------------------------------------
# Webhook signature (Resend signs webhooks with Svix)
# ---------------------------------------------------------------------------

def verify_webhook(secret: str, raw_body: bytes, headers: Dict[str, str], now: Optional[float] = None) -> bool:
    lowered = {k.lower(): v for k, v in headers.items()}
    msg_id = lowered.get("svix-id", "")
    timestamp = lowered.get("svix-timestamp", "")
    signatures = lowered.get("svix-signature", "")
    if not (msg_id and timestamp and signatures and secret):
        return False
    try:
        if abs((now if now is not None else time.time()) - int(timestamp)) > WEBHOOK_TOLERANCE_SECONDS:
            return False
    except ValueError:
        return False
    raw_secret = secret[6:] if secret.startswith("whsec_") else secret
    try:
        key = base64.b64decode(raw_secret)
    except Exception:
        return False
    signed = f"{msg_id}.{timestamp}.".encode() + raw_body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    for part in signatures.split():
        version, _, sig = part.partition(",")
        if version == "v1" and hmac.compare_digest(sig, expected):
            return True
    return False


# ---------------------------------------------------------------------------
# Threading
# ---------------------------------------------------------------------------

def _clean_ids(value: Optional[str]) -> List[str]:
    return re.findall(r"<[^<>\s]+>", value or "")


def find_thread_id(
    db: Session,
    *,
    in_reply_to: Optional[str],
    references: Optional[str],
    subject: str,
    counterparties: List[str],
) -> Optional[uuid.UUID]:
    """Attach a message to an existing conversation, or None to start a new one."""
    ids = _clean_ids(in_reply_to) + _clean_ids(references)
    if ids:
        hit = (
            db.query(PlatformMailMessage)
            .filter(PlatformMailMessage.rfc_message_id.in_(ids))
            .order_by(PlatformMailMessage.created_at.desc())
            .first()
        )
        if hit:
            return hit.thread_id
    key = subject_key(subject)
    people = {c.lower() for c in counterparties if c}
    if not key or not people:
        return None
    since = datetime.utcnow() - timedelta(days=90)
    candidates = (
        db.query(PlatformMailMessage)
        .filter(PlatformMailMessage.subject_key == key, PlatformMailMessage.created_at >= since)
        .order_by(PlatformMailMessage.created_at.desc())
        .limit(50)
        .all()
    )
    for c in candidates:
        involved = {c.from_email.lower()} | {a.get("email", "").lower() for a in (c.to_emails or [])}
        if involved & people:
            return c.thread_id
    return None


# ---------------------------------------------------------------------------
# Receiving
# ---------------------------------------------------------------------------

def fetch_received_email(email_id: str) -> Dict[str, Any]:
    if not api_key():
        raise MailError("RESEND_API_KEY is not set on the server")
    resp = requests.get(f"{RESEND_API}/emails/receiving/{email_id}", headers=_headers(), timeout=20)
    if resp.status_code >= 400:
        raise MailError(f"Resend could not return the received email ({resp.status_code}): {resp.text[:300]}")
    return resp.json()


def _header_value(headers: Any, name: str) -> Optional[str]:
    if isinstance(headers, dict):
        for k, v in headers.items():
            if str(k).lower() == name:
                return str(v)
    elif isinstance(headers, list):
        for h in headers:
            if isinstance(h, dict) and str(h.get("name", "")).lower() == name:
                return str(h.get("value"))
    return None


def handle_received_event(db: Session, payload: Dict[str, Any]) -> Optional[PlatformMailMessage]:
    """Store one `email.received` webhook event. Safe to call twice for the same email."""
    if payload.get("type") != "email.received":
        return None
    data = payload.get("data") or {}
    email_id = data.get("email_id") or data.get("id")
    if not email_id:
        return None
    existing = db.query(PlatformMailMessage).filter(PlatformMailMessage.provider_id == email_id).first()
    if existing:
        return existing

    full = fetch_received_email(email_id)
    sender = parse_address(full.get("from") or data.get("from") or "")
    to = parse_address_list(full.get("to") or data.get("to"))
    cc = parse_address_list(full.get("cc") or data.get("cc"))
    subject = full.get("subject") or data.get("subject") or "(no subject)"
    text = full.get("text")
    html = full.get("html")
    headers = full.get("headers")
    rfc_id = full.get("message_id") or data.get("message_id") or _header_value(headers, "message-id")
    in_reply_to = _header_value(headers, "in-reply-to")
    references = _header_value(headers, "references")

    attachments = []
    for a in (full.get("attachments") or data.get("attachments") or []):
        attachments.append({
            "id": a.get("id"),
            "filename": a.get("filename") or "attachment",
            "content_type": a.get("content_type"),
            "size": a.get("size"),
        })

    thread_id = find_thread_id(
        db, in_reply_to=in_reply_to, references=references, subject=subject,
        counterparties=[sender["email"]],
    ) or uuid.uuid4()

    msg = PlatformMailMessage(
        thread_id=thread_id,
        direction="in",
        from_email=sender["email"] or "unknown",
        from_name=sender["name"],
        to_emails=to,
        cc_emails=cc,
        subject=subject[:998],
        subject_key=subject_key(subject),
        text_body=text,
        html_body=html,
        snippet=make_snippet(text, html),
        rfc_message_id=rfc_id,
        in_reply_to=in_reply_to,
        references=references,
        provider_id=email_id,
        status="received",
        attachments=attachments,
        is_read=False,
        created_at=_parse_created(full.get("created_at") or data.get("created_at")),
    )
    db.add(msg)
    # A new message brings an archived conversation back to the inbox.
    db.query(PlatformMailMessage).filter(PlatformMailMessage.thread_id == thread_id).update(
        {PlatformMailMessage.is_archived: False}, synchronize_session=False
    )
    db.commit()
    db.refresh(msg)
    return msg


def _parse_created(value: Any) -> datetime:
    """Naive UTC datetime from an ISO string, or now."""
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00").replace(" ", "T"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
            return parsed
        except ValueError:
            pass
    return datetime.utcnow()


def download_received_attachment(email_id: str, attachment_id: str) -> Dict[str, Any]:
    """Return {"filename", "content_type", "content"(bytes)} for a received attachment."""
    if not api_key():
        raise MailError("RESEND_API_KEY is not set on the server")
    meta = requests.get(
        f"{RESEND_API}/emails/receiving/{email_id}/attachments/{attachment_id}",
        headers=_headers(), timeout=20,
    )
    if meta.status_code >= 400:
        raise MailError(f"Resend could not return the attachment ({meta.status_code})")
    info = meta.json()
    url = info.get("download_url")
    if not url:
        raise MailError("The attachment has no download link")
    file_resp = requests.get(url, timeout=60)
    if file_resp.status_code >= 400:
        raise MailError("The attachment could not be downloaded")
    return {
        "filename": info.get("filename") or "attachment",
        "content_type": info.get("content_type") or "application/octet-stream",
        "content": file_resp.content,
    }


# ---------------------------------------------------------------------------
# Sending
# ---------------------------------------------------------------------------

def send_message(
    db: Session,
    *,
    sender_user,
    to: List[str],
    cc: List[str],
    subject: str,
    text: str,
    thread_id: Optional[str] = None,
    reply_to_message_id: Optional[str] = None,
    attachments: Optional[List[Dict[str, str]]] = None,
) -> PlatformMailMessage:
    if not api_key():
        raise MailError("Sending is not set up yet: RESEND_API_KEY is missing on the server.")
    to_list = [a.strip() for a in to if a and a.strip()]
    cc_list = [a.strip() for a in cc if a and a.strip()]
    if not to_list:
        raise MailError("Add at least one recipient.")
    for addr in to_list + cc_list:
        if not is_valid_email(addr):
            raise MailError(f"'{addr}' is not a valid email address.")
    if len(to_list) + len(cc_list) > 50:
        raise MailError("Too many recipients (50 at most).")
    if not (text or "").strip():
        raise MailError("Write a message before sending.")
    subject = (subject or "").strip() or "(no subject)"

    attachments = attachments or []
    total = 0
    resend_attachments = []
    stored_attachments = []
    for a in attachments:
        try:
            raw = base64.b64decode(a.get("content", ""), validate=True)
        except Exception:
            raise MailError(f"Attachment '{a.get('filename', '')}' could not be read.")
        total += len(raw)
        if total > MAX_ATTACHMENT_BYTES:
            raise MailError("Attachments are too large (7 MB in total at most).")
        resend_attachments.append({"filename": a.get("filename") or "attachment", "content": a["content"]})
        stored_attachments.append({
            "id": None, "filename": a.get("filename") or "attachment",
            "content_type": a.get("content_type"), "size": len(raw),
        })

    parent = None
    if reply_to_message_id:
        try:
            parent_id = uuid.UUID(str(reply_to_message_id))
        except ValueError:
            raise MailError("The message you are replying to no longer exists.")
        parent = db.query(PlatformMailMessage).filter(PlatformMailMessage.id == parent_id).first()
        if not parent:
            raise MailError("The message you are replying to no longer exists.")
    try:
        resolved_thread = parent.thread_id if parent else (uuid.UUID(str(thread_id)) if thread_id else uuid.uuid4())
    except ValueError:
        raise MailError("The conversation could not be found.")

    headers: Dict[str, str] = {}
    refs = None
    in_reply_to = None
    if parent and parent.rfc_message_id:
        in_reply_to = parent.rfc_message_id
        refs = ((parent.references or "") + " " + parent.rfc_message_id).strip()
        headers["In-Reply-To"] = in_reply_to
        headers["References"] = refs[-900:]

    from_addr = mailbox_address()
    payload: Dict[str, Any] = {
        "from": f"{mailbox_name()} <{from_addr}>",
        "to": to_list,
        "subject": subject,
        "text": text,
        "html": text_to_html(text),
        "reply_to": from_addr,
    }
    if cc_list:
        payload["cc"] = cc_list
    if headers:
        payload["headers"] = headers
    if resend_attachments:
        payload["attachments"] = resend_attachments

    sender_name = " ".join(
        p for p in [getattr(sender_user, "firstName", None), getattr(sender_user, "lastName", None)] if p
    ) or getattr(sender_user, "email", None)

    msg = PlatformMailMessage(
        thread_id=resolved_thread,
        direction="out",
        from_email=from_addr,
        from_name=mailbox_name(),
        to_emails=[{"email": a.lower(), "name": None} for a in to_list],
        cc_emails=[{"email": a.lower(), "name": None} for a in cc_list],
        subject=subject[:998],
        subject_key=subject_key(subject),
        text_body=text,
        html_body=payload["html"],
        snippet=make_snippet(text, None),
        in_reply_to=in_reply_to,
        references=refs,
        attachments=stored_attachments,
        is_read=True,
        sent_by_user_id=getattr(sender_user, "id", None),
        sent_by_name=sender_name,
        status="sent",
    )

    try:
        resp = requests.post(f"{RESEND_API}/emails", json=payload, headers=_headers(), timeout=30)
    except requests.RequestException as exc:
        raise MailError(f"Could not reach Resend: {exc}")
    if resp.status_code >= 400:
        detail = resp.text[:300]
        try:
            detail = resp.json().get("message") or detail
        except ValueError:
            pass
        raise MailError(f"Resend refused the email: {detail}")
    msg.provider_id = (resp.json() or {}).get("id")
    db.add(msg)
    if parent:
        db.query(PlatformMailMessage).filter(PlatformMailMessage.thread_id == resolved_thread).update(
            {PlatformMailMessage.is_archived: False}, synchronize_session=False
        )
    db.commit()
    db.refresh(msg)
    return msg
