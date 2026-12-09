from pydantic import BaseModel, Field, ConfigDict
from typing import Optional

class AgentAuditLogCreate(BaseModel):
    thread_id:str = Field(description="thread_id")
    operator:str = Field(description="operator")
    role:str = Field(description="role")
    tool_name:str = Field(description="tool_name")
    tool_call_id:str = Field(description="tool_call_id")
    decision:str = Field(description="decision")
    tool_args: Optional[dict] = Field(description="tool_args")
    model_config = ConfigDict(from_attributes=True)