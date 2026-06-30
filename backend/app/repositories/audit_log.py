from backend.app.models.audit_log import AuditLog
from backend.app.repositories.base import BaseRepository

class AuditLogRepository(BaseRepository[AuditLog]):
    """Repository handling custom queries and database operations for AuditLog records."""

    def __init__(self):
        super().__init__(AuditLog)

audit_log_repository = AuditLogRepository()
