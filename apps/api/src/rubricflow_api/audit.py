import uuid
from typing import Any

from sqlalchemy.orm import Session

from rubricflow_api.models import AuditLog


def record_audit_event(
    db: Session,
    event_type: str,
    success: bool,
    *,
    user_id: uuid.UUID | None = None,
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            event_type=event_type,
            success=success,
            user_id=user_id,
            ip_address=ip_address,
            details=details,
        )
    )
