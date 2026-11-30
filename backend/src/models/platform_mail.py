"""Platform-level mailbox (hello@biztrack.uk) used from the platform console.

Not tenant-scoped: it belongs to the BizTrack team, not to any workspace.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, Column, DateTime, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID

from ..config.database_config import Base


class PlatformMailMessage(Base):
    """One email received by, or sent from, the platform mailbox."""

    __tablename__ = "platform_mail_messages"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Messages that belong to one conversation share a thread_id.
    thread_id = Column(UUID(as_uuid=True), nullable=False)
    direction = Column(String(3), nullable=False)  # "in" | "out"
    from_email = Column(String(320), nullable=False)
    from_name = Column(String(255), nullable=True)
    to_emails = Column(JSON, default=list)  # list of {"email", "name"}
    cc_emails = Column(JSON, default=list)
    subject = Column(String(998), nullable=False, default="")
    # Subject without Re:/Fwd: prefixes, lower-cased, for threading and search
    subject_key = Column(String(998), nullable=False, default="")
    text_body = Column(Text, nullable=True)
    html_body = Column(Text, nullable=True)
    snippet = Column(String(300), nullable=True)
    # RFC 5322 header values, used to attach replies to the right thread
    rfc_message_id = Column(String(998), nullable=True)
    in_reply_to = Column(String(998), nullable=True)
    references = Column(Text, nullable=True)
    # Resend's id for this email (received or sent); unique, so webhook retries are harmless
    provider_id = Column(String(255), nullable=True, unique=True)
    status = Column(String(20), nullable=False, default="received")  # received | sent | failed
    error = Column(Text, nullable=True)
    # [{"id", "filename", "content_type", "size"}] - bytes are fetched from Resend on demand
    attachments = Column(JSON, default=list)
    is_read = Column(Boolean, nullable=False, default=False)
    is_starred = Column(Boolean, nullable=False, default=False)
    is_archived = Column(Boolean, nullable=False, default=False)
    deleted_at = Column(DateTime, nullable=True)
    sent_by_user_id = Column(UUID(as_uuid=True), nullable=True)
    sent_by_name = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_platform_mail_thread_created", "thread_id", "created_at"),
        Index("ix_platform_mail_created", "created_at"),
        Index("ix_platform_mail_rfc_message_id", "rfc_message_id"),
    )
