from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ...config.database import get_db
from ...api.dependencies import (
    get_current_user,
    get_tenant_context,
    require_tenant_admin_or_super_admin,
)
from ...models.user_models import User

router = APIRouter(prefix="/whatsapp", tags=["WhatsApp"])


class WhatsAppSendRequest(BaseModel):
    phone_number: str
    message: str


class WhatsAppSettingsUpdate(BaseModel):
    is_enabled: Optional[bool] = None
    # Keys are write-only. Leave out (or send null) to keep the saved key.
    app_key: Optional[str] = Field(None, max_length=500)
    auth_key: Optional[str] = Field(None, max_length=500)
    sender_number: Optional[str] = Field(None, max_length=50)
    template_language: Optional[str] = Field(None, max_length=20)
    mot_confirmation_template: Optional[str] = Field(None, max_length=255)
    mot_reminder_template: Optional[str] = Field(None, max_length=255)
    mot_cancellation_template: Optional[str] = Field(None, max_length=255)
    mot_expired_template: Optional[str] = Field(None, max_length=255)
    job_card_template: Optional[str] = Field(None, max_length=255)
    # Optional BotLinkd webhook signing secret (write-only). "" clears it.
    webhook_secret: Optional[str] = Field(None, max_length=500)


class WhatsAppTestRequest(BaseModel):
    phone_number: str
    message: Optional[str] = None


_TEXT_FIELDS = (
    "sender_number",
    "template_language",
    "mot_confirmation_template",
    "mot_reminder_template",
    "mot_cancellation_template",
    "mot_expired_template",
    "job_card_template",
)


def _tenant_id(tenant_context: dict) -> str:
    if not tenant_context:
        raise HTTPException(status_code=400, detail="Tenant context required")
    return str(tenant_context["tenant_id"])


def _webhook_url(token: Optional[str]) -> Optional[str]:
    import os

    if not token:
        return None
    base = (os.getenv("PUBLIC_API_URL") or "").strip().rstrip("/")
    if not base:
        from ...services.invoice_share import get_share_base_url

        base = get_share_base_url() + "/api"
    return f"{base}/public/whatsapp/webhook/{token}"


def _ensure_webhook_token(row) -> None:
    import secrets

    if not row.webhook_token:
        row.webhook_token = secrets.token_urlsafe(32)


def _settings_response(row) -> dict:
    from ...core.secret_box import decrypt_secret, mask_secret
    from ...services.whatsapp_service import service_from_row, whatsapp_service

    workspace_ready = service_from_row(row) is not None
    if workspace_ready:
        active_source = "workspace"
    elif whatsapp_service.configured:
        active_source = "server"
    else:
        active_source = "none"

    data = {
        "provider": "botlinkd",
        "is_enabled": False,
        "has_app_key": False,
        "has_auth_key": False,
        "app_key_hint": None,
        "auth_key_hint": None,
        "last_test_at": None,
        "last_test_ok": None,
        "last_test_error": None,
        "updated_at": None,
        "webhook_url": None,
        "has_webhook_secret": False,
        "last_inbound_at": None,
        **{field: None for field in _TEXT_FIELDS},
    }
    if row is not None:
        app_key = decrypt_secret(row.app_key_encrypted)
        auth_key = decrypt_secret(row.auth_key_encrypted)
        data.update(
            {
                "provider": row.provider or "botlinkd",
                "is_enabled": bool(row.is_enabled),
                "has_app_key": bool(app_key),
                "has_auth_key": bool(auth_key),
                "app_key_hint": mask_secret(app_key),
                "auth_key_hint": mask_secret(auth_key),
                "last_test_at": row.last_test_at.isoformat() if row.last_test_at else None,
                "last_test_ok": row.last_test_ok,
                "last_test_error": row.last_test_error,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
                "webhook_url": _webhook_url(row.webhook_token),
                "has_webhook_secret": bool(row.webhook_secret_encrypted),
                "last_inbound_at": row.last_inbound_at.isoformat() if row.last_inbound_at else None,
                **{field: getattr(row, field) for field in _TEXT_FIELDS},
            }
        )
    data["active_source"] = active_source
    data["server_fallback_available"] = whatsapp_service.configured
    return data


@router.get("/config")
def whatsapp_config(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    """Whether this workspace can send WhatsApp, and through which keys."""
    from ...services.whatsapp_service import get_whatsapp_service

    service = get_whatsapp_service(db, _tenant_id(tenant_context))
    return {
        "configured": service.configured,
        "source": service.source if service.configured else "none",
        "provider": "BotLinkd",
    }


@router.get("/settings")
def get_whatsapp_settings(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_tenant_admin_or_super_admin),
    tenant_context: dict = Depends(get_tenant_context),
):
    from ...services.whatsapp_service import get_tenant_whatsapp_row

    return _settings_response(get_tenant_whatsapp_row(db, _tenant_id(tenant_context)))


@router.put("/settings")
def update_whatsapp_settings(
    body: WhatsAppSettingsUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_tenant_admin_or_super_admin),
    tenant_context: dict = Depends(get_tenant_context),
):
    from ...core.secret_box import encrypt_secret
    from ...models.tenant_whatsapp_settings import TenantWhatsAppSettings
    from ...services.whatsapp_service import get_tenant_whatsapp_row

    tenant_id = _tenant_id(tenant_context)
    row = get_tenant_whatsapp_row(db, tenant_id)
    if row is None:
        row = TenantWhatsAppSettings(tenant_id=tenant_id, provider="botlinkd", is_enabled=False)
        db.add(row)

    fields = body.model_dump(exclude_unset=True)
    keys_changed = False
    for key_field, column in (("app_key", "app_key_encrypted"), ("auth_key", "auth_key_encrypted")):
        value = fields.get(key_field)
        if value is not None and value.strip():
            setattr(row, column, encrypt_secret(value.strip()))
            keys_changed = True
    for field in _TEXT_FIELDS:
        if field in fields:
            value = (fields[field] or "").strip()
            setattr(row, field, value or None)
    if fields.get("is_enabled") is not None:
        row.is_enabled = bool(fields["is_enabled"])
    if "webhook_secret" in fields and fields["webhook_secret"] is not None:
        secret = fields["webhook_secret"].strip()
        row.webhook_secret_encrypted = encrypt_secret(secret) if secret else None
    _ensure_webhook_token(row)

    if row.is_enabled and not (row.app_key_encrypted and row.auth_key_encrypted):
        raise HTTPException(
            status_code=400,
            detail="Add both the App Key and the Auth Key before turning on your WhatsApp connection.",
        )
    if keys_changed:
        row.last_test_at = None
        row.last_test_ok = None
        row.last_test_error = None

    row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)
    return _settings_response(row)


@router.post("/settings/webhook/regenerate")
def regenerate_webhook_url(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_tenant_admin_or_super_admin),
    tenant_context: dict = Depends(get_tenant_context),
):
    """Issue a new incoming-message URL. The old one stops working."""
    import secrets

    from ...models.tenant_whatsapp_settings import TenantWhatsAppSettings
    from ...services.whatsapp_service import get_tenant_whatsapp_row

    tenant_id = _tenant_id(tenant_context)
    row = get_tenant_whatsapp_row(db, tenant_id)
    if row is None:
        row = TenantWhatsAppSettings(tenant_id=tenant_id, provider="botlinkd", is_enabled=False)
        db.add(row)
    row.webhook_token = secrets.token_urlsafe(32)
    row.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(row)
    return _settings_response(row)


@router.delete("/settings")
def disconnect_whatsapp(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_tenant_admin_or_super_admin),
    tenant_context: dict = Depends(get_tenant_context),
):
    """Remove the workspace's saved keys. Sending falls back to the server keys."""
    from ...services.whatsapp_service import get_tenant_whatsapp_row

    row = get_tenant_whatsapp_row(db, _tenant_id(tenant_context))
    if row is not None:
        row.is_enabled = False
        row.app_key_encrypted = None
        row.auth_key_encrypted = None
        row.last_test_at = None
        row.last_test_ok = None
        row.last_test_error = None
        row.updated_at = datetime.utcnow()
        db.commit()
        db.refresh(row)
    return _settings_response(row)


@router.post("/settings/test")
def test_whatsapp_connection(
    body: WhatsAppTestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_tenant_admin_or_super_admin),
    tenant_context: dict = Depends(get_tenant_context),
):
    """Send a test message with the workspace's own saved keys (no fallback)."""
    from ...core.secret_box import decrypt_secret
    from ...services.whatsapp_service import WhatsAppService, get_tenant_whatsapp_row

    if not body.phone_number.strip():
        raise HTTPException(status_code=400, detail="Phone number is required")

    tenant_id = _tenant_id(tenant_context)
    row = get_tenant_whatsapp_row(db, tenant_id)
    app_key = decrypt_secret(row.app_key_encrypted) if row else None
    auth_key = decrypt_secret(row.auth_key_encrypted) if row else None
    if not (app_key and auth_key):
        raise HTTPException(status_code=400, detail="Save your App Key and Auth Key first.")

    tenant = tenant_context.get("tenant")
    workspace_name = getattr(tenant, "name", None) or "your workspace"
    message = (body.message or "").strip() or (
        f"This is a test message from {workspace_name} on BizTrack. "
        "Your WhatsApp connection is working."
    )
    service = WhatsAppService(app_key=app_key, auth_key=auth_key, source="workspace")
    success, provider_status, error = service.send_message(body.phone_number, message)

    row.last_test_at = datetime.utcnow()
    row.last_test_ok = bool(success)
    row.last_test_error = None if success else (error or "WhatsApp send failed")[:1000]
    db.commit()
    db.refresh(row)

    return {
        "success": bool(success),
        "provider_status": provider_status,
        "error": None if success else row.last_test_error,
        "settings": _settings_response(row),
    }


@router.post("/send")
def whatsapp_send(
    body: WhatsAppSendRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    tenant_context: dict = Depends(get_tenant_context),
):
    from ...services.whatsapp_service import get_whatsapp_service

    if not body.phone_number.strip():
        raise HTTPException(status_code=400, detail="Phone number is required")
    if not body.message.strip():
        raise HTTPException(status_code=400, detail="Message is required")

    service = get_whatsapp_service(db, _tenant_id(tenant_context))
    success, provider_status, error = service.send_message(body.phone_number, body.message)
    if not success:
        raise HTTPException(status_code=502, detail=error or "WhatsApp send failed")
    return {
        "message": "WhatsApp message sent successfully",
        "to": body.phone_number,
        "provider_status": provider_status,
    }
