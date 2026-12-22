# StateGraph 组装、条件边

from langgraph.graph import StateGraph, START, END
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.types import RetryPolicy
from .state import AgentState
from .nodes import call_model, router, tools_node
from src.agent.validate_node import validate_node
from src.tools.mcp_servers.schemas import ErrorCode
import json

def handle_tool_error(state: AgentState)-> dict:
    """当工具重试彻底失败后，生成一个兜底的 ToolMessage，让模型能优雅收尾"""
    print("[error_handler] 工具重试彻底失败，执行兜底逻辑")
    tool_calls = state.get("pending_tool_calls") or []
    if not tool_calls:
        last_message = state["messages"][-1]
        if isinstance(last_message, AIMessage):
            tool_calls = list(last_message.tool_calls)

    if not tool_calls:
        return {"messages": [], "pending_tool_calls": []}

    current = tool_calls[0]
    return {
        "messages": [
            ToolMessage(
                content=json.dumps({
                    "error": True,
                    "code": ErrorCode.RETRY_EXHAUSTED.value,
                    "message": "服务重试次数已达上限，暂时无法获取数据，请稍后再试。",
                    "retryable": False
                }, ensure_ascii=False),
                tool_call_id=current.get("id"),
                status="error"
            )
        ],
        "pending_tool_calls": tool_calls[1:],
    }


def route_after_tools(state: AgentState) -> str:
    return "tools_node" if state.get("pending_tool_calls") else "call_model"

def route_validatie(state: AgentState) -> str:
    if state.get("validation_feedback") and state.get("validation_retry_count", 0) < 3:
        return "retry" 
    
    return "end"

def build_react_graph(checkpointer=None) -> StateGraph:
    builder = StateGraph(AgentState)
    builder.add_node("call_model", call_model)
    builder.add_node("validate_node", validate_node)
    builder.add_node("tools_node", 
                    tools_node, 
                    retry_policy = RetryPolicy(
                        max_attempts=3,
                        backoff_factor=2.0,
                        jitter=True,
                        retry_on=(ConnectionError,TimeoutError)
                    ),
                    error_handler= handle_tool_error)
   
    builder.add_edge(START, "call_model")
    builder.add_conditional_edges(
        "call_model",
        router,
        {
            "tools": "tools_node",
            "end": "validate_node"
        }
    )
    builder.add_conditional_edges(
        "validate_node",
        route_validatie,
        {
            "retry" : "call_model",
            "end" : END
        }
    )   
    builder.add_conditional_edges(
        "tools_node",
        route_after_tools,
        {
            "tools_node": "tools_node",
            "call_model": "call_model",
        },
    )
    return builder.compile(checkpointer=checkpointer)
