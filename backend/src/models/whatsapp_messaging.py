"""WhatsApp message log, marketing broadcasts and opt-outs (per workspace)."""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID

from ..config.database_config import Base


class WhatsAppMessage(Base):
    """One WhatsApp message sent or received by a workspace."""

    __tablename__ = "whatsapp_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    # "in" (customer -> workspace) or "out" (workspace -> customer)
    direction = Column(String(3), nullable=False)
    # Digits only, international format (e.g. 447700900123)
    phone = Column(String(32), nullable=False)
    contact_name = Column(String(255), nullable=True)
    body = Column(Text, nullable=True)
    message_type = Column(String(30), nullable=False, default="text")  # text | template | media | other
    template_name = Column(String(255), nullable=True)
    # reply | broadcast | invoice | mot | job_card | report | test | notification | inbound
    kind = Column(String(30), nullable=False, default="notification")
    status = Column(String(20), nullable=False, default="sent")  # sent | failed | received
    error = Column(Text, nullable=True)
    lead_id = Column(UUID(as_uuid=True), nullable=True)
    customer_id = Column(UUID(as_uuid=True), nullable=True)
    broadcast_id = Column(UUID(as_uuid=True), nullable=True)
    user_id = Column(UUID(as_uuid=True), nullable=True)
    provider_event_id = Column(String(255), nullable=True)
    read_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_whatsapp_messages_tenant_phone_created", "tenant_id", "phone", "created_at"),
        Index("ix_whatsapp_messages_tenant_created", "tenant_id", "created_at"),
        Index("ix_whatsapp_messages_broadcast", "broadcast_id"),
        UniqueConstraint("tenant_id", "provider_event_id", name="uq_whatsapp_messages_tenant_event"),
    )


class WhatsAppBroadcast(Base):
    """A marketing message sent with an approved template to many contacts."""

    __tablename__ = "whatsapp_broadcasts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False)
    template_name = Column(String(255), nullable=False)
    language = Column(String(20), nullable=True)
    # List of strings; may contain {first_name}, {last_name}, {name}, {company}
    body_params = Column(JSON, default=list)
    audience = Column(String(20), nullable=False, default="customers")  # customers | leads | both
    status = Column(String(20), nullable=False, default="queued")  # queued | sending | completed | failed
    total_recipients = Column(Integer, nullable=False, default=0)
    sent_count = Column(Integer, nullable=False, default=0)
    failed_count = Column(Integer, nullable=False, default=0)
    skipped_count = Column(Integer, nullable=False, default=0)
    error = Column(Text, nullable=True)
    created_by_id = Column(UUID(as_uuid=True), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)


class WhatsAppOptOut(Base):
    """A phone number that asked not to receive marketing messages."""

    __tablename__ = "whatsapp_opt_outs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    phone = Column(String(32), nullable=False)
    source = Column(String(30), nullable=False, default="manual")  # manual | keyword
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (UniqueConstraint("tenant_id", "phone", name="uq_whatsapp_opt_outs_tenant_phone"),)


__all__ = ["WhatsAppMessage", "WhatsAppBroadcast", "WhatsAppOptOut"]
