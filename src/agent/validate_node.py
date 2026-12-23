from langchain_core.messages import AIMessage, ToolMessage
from src.agent.state import AgentState
from src.validation.field_validator import Validators
import json
from src.observability.langfuse_client import observe_span

async def validate_node(state: AgentState) -> dict:
    """检查模型最终回复中的关键字段是否与最近 ToolMessage 一致。"""

    messages = state.get("messages", [])

    if not messages:
        return {
            "validation_feedback": None,
            "validation_retry_count": 0
            }

    last_tool = None
    for message in reversed(messages):
        if isinstance(message, ToolMessage):
            last_tool = message
            break
    print(f"工具消息:{last_tool}")

    if not last_tool or last_tool.status == "error":
        return {"validation_feedback": None, "validation_retry_count": 0}

    tool_name = None
    for message in reversed(messages):
        if isinstance(message, AIMessage) and message.tool_calls:
            for t in message.tool_calls:
                if t.get("id") == last_tool.tool_call_id:
                    print(f"通过tool_call_id找最后的工具名，{t}")
                    tool_name = t.get("name")
                    print(f"找到了真实的工具名：{tool_name}")
                    break
            if tool_name:
                break

    if not tool_name or tool_name not in Validators.tool_validator_map:
        return {"validation_feedback": None, "validation_retry_count": 0}

    last_ai = None
    for message in reversed(messages):
        if isinstance(message, AIMessage) and not message.tool_calls:
            last_ai = message
            break

    if not last_ai:
        return {"validation_feedback": None, "validation_retry_count": 0}
    
    reply = last_ai.content
    print(f'ai reply: {reply}')

    try:
        tool_data = json.loads(last_tool.content)
    except json.JSONDecodeError:
        return {"validation_feedback": None, "validation_retry_count": 0}

    if not isinstance(tool_data, dict):
        return {"validation_feedback": None, "validation_retry_count": 0}

    with observe_span(name="validate_node",input={"tool_name": tool_name, "reply": reply, "tool_data": tool_data}, metadata= {"tool_name": tool_name}) as span:
        validator = Validators.tool_validator_map[tool_name]
        feedback = validator.validate(reply, tool_data)
    
        if feedback:
            count = state.get("validation_retry_count", 0) + 1
            span.update(output={"feedback": feedback, "retry_count": count})
            return {
                "validation_feedback": feedback,
                "validation_retry_count": count,
            }
        
        span.update(output={"result": "passed"})
        return {"validation_feedback": None, "validation_retry_count": 0}

    