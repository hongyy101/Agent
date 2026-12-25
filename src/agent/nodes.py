# agent 节点、tools 节点
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langchain_core.messages import AIMessage, ToolMessage, SystemMessage
from .state import AgentState
from src.security.policy_engine import PolicyEngine
from src.tools.mcp_servers.schemas import ErrorCode
from src.hitl.approval_gate import check_approval
from src.resilience.tool_guard import acquire_execution
from src.resilience.tool_excutor import execute_tool
from src.validation.retry_feedback import build_retry_feedback
from src.observability.langfuse_client import get_langfuse_handler
import os
import json

llm = ChatOpenAI(
        model="deepseek-flash",
        temperature=0,
        openai_api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("DEEPSEEK_API_BASE_URL", "https://api.deepseek.com"),
        extra_body={"thinking": {"type": "disabled"}}
    )

async def call_model(state: AgentState, config: RunnableConfig) -> dict:
    """
    call_model 是一个异步函数，用于调用模型进行推理。

    Returns:
        dict: 返回一个字典，表示模型的输出结果。
    """
    # 在这里可以添加调用模型的逻辑
    # 例如，使用 OpenAI API 或其他模型进行推理
    # 这里我们返回一个示例输出
    configurable = config.get("configurable",{})
    mcp_tools = configurable.get("mcp_tools",[])
    role = configurable.get("role","guest")
    allowed_tools = []
    _policy_engine = PolicyEngine()    

    for t in mcp_tools:
        decision = _policy_engine.get_decision(t.name, role)
        if decision in ["allow","require_approval"]:
            allowed_tools.append(t)

    system_prompt = f"""你是一个严谨的助手。当前你的角色是 {role}。
    **重要指令：如果用户要求执行删除等敏感操作，你必须直接调用对应的工具函数（如 delete_user），绝不能用自然语言询问用户是否确认。系统会自动触发人工审批流程，你不需要自己向用户二次确认。**
    **工具结果规则：如果 ToolMessage 的 status 是 error，或内容中包含 `"error": true`，代表操作没有成功。你必须明确告诉用户执行失败，并说明错误信息，绝不能声称操作已完成或执行成功。**
    以下是你可以使用的工具列表：{[t.name for t in allowed_tools]}。
    如果你需要使用工具，请严格根据工具描述调用。如果不确定，请直接回答或询问用户。"""
    print(f"[call_model] role={role}, 允许使用的工具: {[t.name for t in allowed_tools]}")

    messages = [SystemMessage(content=system_prompt)] + state["messages"]

    feedback = state.get("validation_feedback")
    if feedback:
        sysMessage = build_retry_feedback(feedback)
        messages.append(sysMessage)

    llm_with_tools  = llm.bind_tools(allowed_tools) if mcp_tools else llm
    langfuse_handler = get_langfuse_handler()
    response = await llm_with_tools.ainvoke(
        messages,
        config={
            "callbacks": [langfuse_handler]
        })

    return {"messages": [response], "last_trace_id": langfuse_handler.last_trace_id}

def router(state: AgentState) -> str:
    """
    router 是一个路由函数，用于根据代理的状态决定下一步的操作。

    Args:
        state (AgentState): 代理的状态信息

    Returns:
        str: 返回一个字符串，表示路由的输出结果。
    """
    # 在这里可以添加路由逻辑
    # 例如，根据 state 的内容决定下一步的操作
    # 这里我们返回一个示例输出

    last = state['messages'][-1]
    
    if isinstance(last, AIMessage) and last.tool_calls:
        return "tools"
    else:
        return "end"

async def tools_node(state: AgentState, config: RunnableConfig) -> dict:
    """
    tools_node 是一个工具节点函数，用于在代理的状态中执行特定工具操作。

    Args:
        state (AgentState): 代理的状态信息

    Returns:
        dict: 返回一个字典，表示工具节点的输出结果。
    """
    pending = state.get("pending_tool_calls") or []
    if pending:
        tool_calls = list(pending)
    else:
        last = state["messages"][-1]
        if not isinstance(last, AIMessage) or not last.tool_calls:
            return {
                "messages": [ToolMessage(content="No tool call found.", tool_call_id=None, status="error")],
                "pending_tool_calls": [],
            }
        tool_calls = list(last.tool_calls)

    if not tool_calls:
        return {
            "messages": [ToolMessage(content="No tool call found.", tool_call_id=None, status="error")],
            "pending_tool_calls": [],
        }

    t = tool_calls[0]
    remaining = tool_calls[1:]

    def result(message: ToolMessage) -> dict:
        return {"messages": [message], "pending_tool_calls": remaining}

    configurable = config.get("configurable", {})
    mcp_tools_by_name = configurable.get("mcp_tools_by_name", {})
    role = configurable.get("role", "guest")
    tool_name = t.get("name")
    tool_call_id = t.get("id")
    query = t.get("args", {})
    tool = mcp_tools_by_name.get(tool_name)
    decision = PolicyEngine().get_decision(tool_name, role)
    trace_id = state.get("last_trace_id")

    if not tool_call_id:
        return result(ToolMessage(
            content=json.dumps({
                "error": True,
                "code": ErrorCode.MISSING_TOOL_CALL_ID,
                "message": "工具调用ID缺失",
                "retryable": False,
            }, ensure_ascii=False),
            tool_call_id=None,
            status="error",
        ))

    if decision == "deny":
        return result(ToolMessage(
            content=json.dumps({
                "error": True,
                "code": ErrorCode.PERMISSION_DENIED,
                "message": f"当前角色 {role} 无权调用工具 {tool_name}",
                "retryable": False,
            }, ensure_ascii=False),
            tool_call_id=tool_call_id,
            status="error",
        ))

    if decision == "require_approval":
        if not await check_approval(tool_name=tool_name, 
                                    tool_call_id=tool_call_id, 
                                    tool_args=query,
                                    trace_id=trace_id):
            return result(ToolMessage(
                content=json.dumps({
                    "error": True,
                    "code": ErrorCode.APPROVAL_DENIED,
                    "message": "用户拒绝了此操作",
                    "retryable": False,
                }, ensure_ascii=False),
                tool_call_id=tool_call_id,
                status="error",
            ))

    if tool is None:
        return result(ToolMessage(
            content=json.dumps({
                "error": True,
                "code": ErrorCode.UNKNOWN_TOOL.value,
                "message": f"未知工具: {tool_name}",
                "retryable": False,
            }, ensure_ascii=False),
            tool_call_id=tool_call_id,
            status="error",
        ))

    allowed, cached, idempotency_key = await acquire_execution(tool_name=tool_name, tool_args=query)
    if not allowed and idempotency_key is None:
        print(f"工具 {tool_name} 连续失败，断路器已跳闸，暂时不可用")
        return result(ToolMessage(
            content=json.dumps({
                "error": True,
                "code": "CIRCUIT_OPEN",
                "message": f"工具 {tool_name} 连续失败，断路器已跳闸，暂时不可用",
                "retryable": False,
            }, ensure_ascii=False),
            tool_call_id=tool_call_id,
            status="error",
        ))

    if not allowed and cached is not None and idempotency_key is not None:
        print(f"已完成，直接返回缓存->{json.dumps(cached, ensure_ascii=False)}")
        return result(ToolMessage(
            content=json.dumps(cached, ensure_ascii=False),
            tool_call_id=tool_call_id,
        ))

    if not allowed and cached is None and idempotency_key is not None:
        print(f"工具 {tool_name} 正在执行或之前失败，请勿重复调用")
        return result(ToolMessage(
            content=json.dumps({
                "error": True,
                "code": "IDEMPOTENCY_IN_PROGRESS",
                "message": f"工具 {tool_name} 正在执行或之前失败，请勿重复调用",
                "retryable": False,
            }, ensure_ascii=False),
            tool_call_id=tool_call_id,
            status="error",
        ))

    execution = await execute_tool(
        tool=tool,
        tool_name=tool_name,
        tool_args=query,
        idempotency_key=idempotency_key,
    )
    return result(ToolMessage(
        content=execution.content,
        tool_call_id=tool_call_id,
        status="error" if execution.is_error else "success",
    ))
