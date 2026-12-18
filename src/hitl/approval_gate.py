from langgraph.types import interrupt

async def check_approval(tool_name:str, tool_call_id: str, tool_args:dict)->bool:
    approval = interrupt({
                    "type" : "approval_required",
                    "tool_name": tool_name,
                    "tool_args": tool_args,
                    "tool_call_id": tool_call_id,
                    "message": f"是否批准执行 {tool_name}?"
                })

    if isinstance(approval, dict):
        is_approved = approval.get("decision") == "APPROVED"
    else:
        is_approved = approval == "APPROVED"

    return is_approved
        