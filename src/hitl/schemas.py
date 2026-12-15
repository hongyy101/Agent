from pydantic import BaseModel, Field,ConfigDict
from typing import Optional, Literal
from datetime import datetime

class ApprovalTicketRequest(BaseModel):
    thread_id:str = Field(description="thread_id")
    decision:Literal["APPROVED","REJECTED"] = Field(default="REJECTED", description="decision")

class ApprovalRequest(ApprovalTicketRequest):
    ticket_id: int

class AgentAuditLogCreate(BaseModel):
    thread_id:str = Field(description="thread_id")
    operator:str = Field(description="operator")
    role:str = Field(description="role")
    tool_name:str = Field(description="tool_name")
    tool_call_id:str = Field(description="tool_call_id")
    decision:Literal["APPROVED","REJECTED"] = Field(default="REJECTED", description="decision")
    tool_args: Optional[dict] = Field(description="tool_args")
    model_config = ConfigDict(from_attributes=True)

class AgentAuditLogResponse(AgentAuditLogCreate):
    id:int = Field(description="id")
    created_at: datetime

class ApprovalTicketCreate(BaseModel):
    thread_id:str = Field(description="thread_id")
    tool_name:str = Field(description="tool_name")
    tool_call_id:str =  Field(description="tool_call_id")
    tool_args:str = Field(description="tool_args")
    requester:str = Field(description="requester")
    status:Literal["PENDING","APPROVED","REJECTED","TIMEOUT"] = Field(default="PENDING", description="status")
    expires_at:datetime = Field(description="expires_at")
    timeout_reason:Optional[str] = Field(default= None, description="timeout_reason")

class ApprovalTicketResponse(ApprovalTicketCreate):
    id:int = Field(description="id")
    created_at:datetime = Field(description="created_at")
    updated_at:datetime = Field(description="updated_at")