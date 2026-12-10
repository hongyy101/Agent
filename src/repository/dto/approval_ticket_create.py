from pydantic import BaseModel, Field

class ApprovalTicketCreate(BaseModel):
    thread_id:str = Field(description="thread_id")
    tool_name:str = Field(description="tool_name")
    tool_call_id:str =  Field(description="tool_call_id")
    tool_args:str = Field(description="tool_args")
    requester:str = Field(description="requester")
    status:str = Field(description="status")