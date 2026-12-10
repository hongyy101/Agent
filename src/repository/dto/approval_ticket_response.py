from src.repository.dto.approval_ticket_create import ApprovalTicketCreate
from pydantic import Field
from datetime import datetime

class ApprovalTicketResponse(ApprovalTicketCreate):
    id:int = Field(description="id")
    created_at:datetime = Field(description="created_at")
    updated_at:datetime = Field(description="updated_at")