from langgraph.types import interrupt
from src.observability.langfuse_client import observe_span

async def check_approval(tool_name:str, tool_call_id: str, tool_args:dict)->bool:
    with observe_span(name="check_approval", input=tool_args, metadata={"tool_name": tool_name, "tool_args": tool_args}) as span:
        approval = interrupt({
            "type": "approval_required",
            "tool_name": tool_name,
            "tool_args": tool_args,
            "tool_call_id": tool_call_id,
            "message": f"是否批准执行 {tool_name}?",
        })

        if isinstance(approval, dict):
            is_approved = approval.get("decision") == "APPROVED"
        else:
            is_approved = approval == "APPROVED"

        span.update(output = {"approved": is_approved})
        return is_approved
        