"""Audit log: who did what, and when. Rows are only ever added.

The app's MySQL account is given INSERT and SELECT only on this table.
Never put passwords, secret keys or face images in `details`.
"""

from __future__ import annotations

from sqlalchemy import JSON, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from ..extensions import db
from .base import CreatedAtMixin

FORBIDDEN_KEYS = {"password", "password_hash", "secret", "secret_key", "api_key", "token", "image"}


class AuditLog(CreatedAtMixin, db.Model):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_time", "created_at"),
        Index("ix_audit_entity", "entity", "entity_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    entity: Mapped[str | None] = mapped_column(String(64))
    entity_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict | None] = mapped_column(JSON)
    ip_address: Mapped[str | None] = mapped_column(String(45))


def audit(action: str, *, user_id=None, entity=None, entity_id=None, details=None, ip_address=None) -> AuditLog:
    """Add an audit row to the current transaction (it is saved when the transaction commits)."""
    if details:
        leaked = FORBIDDEN_KEYS & {k.lower() for k in details}
        if leaked:
            raise ValueError(f"Audit details must not contain: {', '.join(sorted(leaked))}")
    row = AuditLog(user_id=user_id, action=action, entity=entity, entity_id=entity_id,
                   details=details, ip_address=ip_address)
    db.session.add(row)
    return row
