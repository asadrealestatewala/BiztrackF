import uuid
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID

from ..config.database_config import Base


class TenantWhatsAppSettings(Base):
    """A workspace's own WhatsApp (BotLinkd) connection.

    When ``is_enabled`` is true and both keys are present, every WhatsApp
    message the workspace sends goes through these keys. Otherwise the
    server-wide BOTLINKD_* environment keys are used as a fallback.

    The keys are stored encrypted (see ``core.secret_box``) and are never
    returned by the API.
    """

    __tablename__ = "tenant_whatsapp_settings"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    provider = Column(String(50), nullable=False, default="botlinkd")
    is_enabled = Column(Boolean, nullable=False, default=False)
    app_key_encrypted = Column(Text, nullable=True)
    auth_key_encrypted = Column(Text, nullable=True)
    sender_number = Column(String(50), nullable=True)
    template_language = Column(String(20), nullable=True)
    # Names of templates approved on the workspace's own WhatsApp account.
    # Empty means "use the server default".
    mot_confirmation_template = Column(String(255), nullable=True)
    mot_reminder_template = Column(String(255), nullable=True)
    mot_cancellation_template = Column(String(255), nullable=True)
    mot_expired_template = Column(String(255), nullable=True)
    job_card_template = Column(String(255), nullable=True)
    # Secret part of this workspace's incoming-message webhook URL.
    webhook_token = Column(String(64), nullable=True, unique=True, index=True)
    # Optional BotLinkd HMAC signing secret (encrypted).
    webhook_secret_encrypted = Column(Text, nullable=True)
    last_inbound_at = Column(DateTime, nullable=True)
    last_test_at = Column(DateTime, nullable=True)
    last_test_ok = Column(Boolean, nullable=True)
    last_test_error = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
