from src.repository.dto.agent_audit_log_create import AgentAuditLogCreate
from pydantic import Field
from datetime import datetime

class AgentAuditLogResponse(AgentAuditLogCreate):
    id:int = Field(description="id")
    created_at: datetime