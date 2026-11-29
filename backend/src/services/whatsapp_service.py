import logging
import os
import re
from typing import Any, Dict, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

WHATSAPP_API_URL = "https://botlinkd.com/api/whatsapp/message"
WHATSAPP_TEMPLATE_API_URL = "https://botlinkd.com/api/whatsapp/template"

_NOT_CONFIGURED = (
    "WhatsApp is not connected. Connect your WhatsApp API in Settings > Integrations."
)


# Message kind -> (env var holding the server-wide template name, built-in default)
TEMPLATE_KINDS: Dict[str, Tuple[Optional[str], str]] = {
    "mot_confirmation": (None, "mot_reservation"),
    "mot_reminder": ("BOTLINKD_MOT_REMINDER_TEMPLATE", ""),
    "mot_cancellation": ("BOTLINKD_MOT_CANCELLATION_TEMPLATE", ""),
    "mot_expired": ("BOTLINKD_MOT_EXPIRED_TEMPLATE", ""),
    "job_card": ("BOTLINKD_JOB_CARD_TEMPLATE", ""),
}


class WhatsAppService:
    """Sends WhatsApp messages through BotLinkd.

    The module-level ``whatsapp_service`` uses the server-wide BOTLINKD_* keys.
    Use ``get_whatsapp_service(db, tenant_id)`` to send with a workspace's own
    keys when it has connected them, falling back to the server keys.
    """

    def __init__(
        self,
        app_key: Optional[str] = None,
        auth_key: Optional[str] = None,
        source: str = "server",
        language: Optional[str] = None,
        templates: Optional[Dict[str, Optional[str]]] = None,
        tenant_id: Optional[str] = None,
    ) -> None:
        self.app_key = app_key if app_key is not None else os.getenv("BOTLINKD_APP_KEY", "")
        self.auth_key = auth_key if auth_key is not None else os.getenv("BOTLINKD_AUTH_KEY", "")
        self.source = source
        self._language = (language or "").strip() or None
        self._templates = {k: (v or "").strip() for k, v in (templates or {}).items()}
        # When set, every send is recorded in the workspace's WhatsApp message log.
        self.tenant_id = str(tenant_id) if tenant_id else None

    @property
    def configured(self) -> bool:
        return bool(self.app_key and self.auth_key)

    @property
    def language(self) -> str:
        return self._language or os.getenv("BOTLINKD_TEMPLATE_LANGUAGE", "en") or "en"

    def template_name(self, kind: str) -> str:
        """Template name for a message kind: workspace override, else server default."""
        override = self._templates.get(kind)
        if override:
            return override
        env_name, default = TEMPLATE_KINDS.get(kind, (None, ""))
        if env_name:
            return (os.getenv(env_name) or "").strip() or default
        return default

    def _clean_phone(self, phone: str) -> str:
        cleaned = re.sub(r"[^0-9+]", "", str(phone or "")).strip()
        if cleaned.startswith("+"):
            cleaned = cleaned[1:]
        return cleaned

    def bind(self, tenant_id) -> "WhatsAppService":
        """A copy of this sender that logs its messages for ``tenant_id``."""
        clone = WhatsAppService(
            app_key=self.app_key,
            auth_key=self.auth_key,
            source=self.source,
            language=self._language,
            templates=self._templates,
            tenant_id=tenant_id,
        )
        return clone

    def _log(self, phone, *, body, message_type, template, kind, result, log) -> None:
        if not self.tenant_id or not self.configured:
            return
        try:
            from .whatsapp_inbox_service import record_outbound

            success, _, error = result
            record_outbound(
                self.tenant_id,
                phone,
                body=body,
                message_type=message_type,
                template_name=template,
                kind=kind or "notification",
                success=success,
                error=error,
                **(log or {}),
            )
        except Exception as exc:  # logging must never break a send
            logger.warning("Could not record WhatsApp message for tenant %s: %s", self.tenant_id, exc)

    def send_message(
        self,
        to_phone: str,
        message: str,
        kind: Optional[str] = None,
        log: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        result = self._send_text(to_phone, message)
        self._log(to_phone, body=message, message_type="text", template=None, kind=kind, result=result, log=log)
        return result

    def send_template_message(
        self,
        to_phone: str,
        template: str,
        language: str = "en",
        body_params: Optional[list] = None,
        kind: Optional[str] = None,
        log: Optional[Dict[str, Any]] = None,
        display_body: Optional[str] = None,
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        result = self._send_template(to_phone, template, language, body_params)
        body = display_body
        if body is None:
            params = ", ".join(str(p) for p in (body_params or []) if p not in (None, ""))
            body = f"[Template: {template}]" + (f" {params}" if params else "")
        self._log(
            to_phone, body=body, message_type="template", template=template, kind=kind, result=result, log=log
        )
        return result

    def _send_text(self, to_phone: str, message: str) -> Tuple[bool, Optional[str], Optional[str]]:
        """Send a free-form WhatsApp message via BotLinkd.

        Free-form messages only work within an open customer-service window
        (after the customer initiated the conversation). For business-initiated
        messages use send_template_message instead.

        Returns (success, provider_status, error_message).
        """
        phone = self._clean_phone(to_phone)
        if not phone:
            return False, None, "Receiver phone number is required"
        if not self.configured:
            return False, None, _NOT_CONFIGURED

        payload = {
            "appkey": self.app_key,
            "authkey": self.auth_key,
            "to": phone,
            "message": message,
        }
        return self._post(WHATSAPP_API_URL, payload)

    def _send_template(
        self,
        to_phone: str,
        template: str,
        language: str = "en",
        body_params: Optional[list] = None,
    ) -> Tuple[bool, Optional[str], Optional[str]]:
        """Send an approved WhatsApp template via BotLinkd.

        Meta requires approved templates for business-initiated messages
        (outside the 24-hour customer-service window).

        Returns (success, provider_status, error_message).
        """
        phone = self._clean_phone(to_phone)
        if not phone:
            return False, None, "Receiver phone number is required"
        if not self.configured:
            return False, None, _NOT_CONFIGURED
        if not template:
            return False, None, "Template name is required"

        payload = {
            "appkey": self.app_key,
            "authkey": self.auth_key,
            "to": phone,
            "template": template,
            "language": language or "en",
        }
        if body_params:
            for index, value in enumerate(body_params):
                payload[f"body_params[{index}]"] = str(value or "")
        return self._post(WHATSAPP_TEMPLATE_API_URL, payload)

    def _post(self, url: str, payload: Dict[str, Any]) -> Tuple[bool, Optional[str], Optional[str]]:
        try:
            resp = requests.post(url, data=payload, timeout=30)
        except requests.RequestException as e:
            logger.error("BotLinkd request failed: %s", e)
            return False, None, f"BotLinkd request failed: {e}"

        try:
            data = resp.json()
        except ValueError:
            data = {"raw": resp.text}

        status = data.get("status")
        if resp.status_code >= 400 or (status and str(status).lower() != "success"):
            detail = data.get("data") or data.get("message") or data.get("detail") or data.get("raw")
            logger.error("BotLinkd send failed (%s): %s", resp.status_code, data)
            return False, str(resp.status_code), str(detail or "Unknown BotLinkd error")

        provider = data.get("data") or {}
        return True, str(provider.get("status_code", "200")), None


whatsapp_service = WhatsAppService()


def get_tenant_whatsapp_row(db, tenant_id):
    from ..models.tenant_whatsapp_settings import TenantWhatsAppSettings

    if not tenant_id:
        return None
    return (
        db.query(TenantWhatsAppSettings)
        .filter(TenantWhatsAppSettings.tenant_id == str(tenant_id))
        .first()
    )


def service_from_row(row) -> Optional[WhatsAppService]:
    """Build a service from a workspace's saved settings, or None if not usable."""
    if row is None or not row.is_enabled:
        return None
    from ..core.secret_box import decrypt_secret

    app_key = decrypt_secret(row.app_key_encrypted)
    auth_key = decrypt_secret(row.auth_key_encrypted)
    if not (app_key and auth_key):
        return None
    return WhatsAppService(
        app_key=app_key,
        auth_key=auth_key,
        source="workspace",
        tenant_id=str(row.tenant_id),
        language=row.template_language,
        templates={
            "mot_confirmation": row.mot_confirmation_template,
            "mot_reminder": row.mot_reminder_template,
            "mot_cancellation": row.mot_cancellation_template,
            "mot_expired": row.mot_expired_template,
            "job_card": row.job_card_template,
        },
    )


def get_whatsapp_service(db, tenant_id) -> WhatsAppService:
    """The WhatsApp sender for a workspace.

    Uses the workspace's own connected keys when it has enabled them,
    otherwise the server-wide BOTLINKD_* keys.
    """
    if db is not None and tenant_id:
        try:
            service = service_from_row(get_tenant_whatsapp_row(db, tenant_id))
            if service is not None:
                return service
        except Exception as exc:  # never block a send on a settings lookup problem
            logger.warning("Could not load WhatsApp settings for tenant %s: %s", tenant_id, exc)
    if tenant_id:
        return whatsapp_service.bind(tenant_id)
    return whatsapp_service