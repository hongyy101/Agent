# agent 节点、tools 节点
from datetime import datetime
from langchain_core.runnables import RunnableConfig
from langchain_openai import ChatOpenAI
from langchain_core.messages import AIMessage, ToolMessage, SystemMessage
from .state import AgentState
from src.security.policy_engine import PolicyEngine
from src.tools.mcp_servers.schemas import ErrorCode
from langgraph.types import interrupt
from src.resilience.circuit_breaker import CircuitBreaker
from src.resilience.idempotency import build_idempotency_key, save_result, try_acquire
import os
import json

llm = ChatOpenAI(
        model="deepseek-flash",
        temperature=0,
        openai_api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("DEEPSEEK_API_BASE_URL", "https://api.deepseek.com")
        )

_breakers: dict[str, CircuitBreaker] = {}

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
    以下是你可以使用的工具列表：{[t.name for t in allowed_tools]}。
    如果你需要使用工具，请严格根据工具描述调用。如果不确定，请直接回答或询问用户。"""
    print(f"[call_model] role={role}, 允许使用的工具: {[t.name for t in allowed_tools]}")

    messages = [SystemMessage(content=system_prompt)] + state["messages"]

    llm_with_tools  = llm.bind_tools(allowed_tools) if mcp_tools else llm
    response = await llm_with_tools.ainvoke(messages)

    return {"messages": [response]}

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
    # 在这里可以添加对 state 的处理逻辑
    # 例如，调用特定的工具或执行操作
    # 这里我们返回一个示例输出
    last = state['messages'][-1] 
    if not isinstance(last, AIMessage) or not last.tool_calls:
        return {"messages": [ToolMessage(content="No tool call found.", tool_call_id=None)]}

    configurable = config.get("configurable",{})
    mcp_tools_by_name = configurable.get("mcp_tools_by_name",{})
    role = configurable.get("role","guest")
    tool_messages = []
    _policy_engine  = PolicyEngine()
    for t in last.tool_calls:
        tool_name = t.get("name")
        tool_call_id = t.get("id")
        query = t.get("args", {})
        tool = mcp_tools_by_name.get(tool_name)  
        decision = _policy_engine.get_decision(tool_name, role)
        breaker = _get_breaker(tool_name=tool_name)
        
        if not tool_call_id:
            tool_messages.append(ToolMessage(
                content=json.dumps({
                    "error": True,
                    "code": ErrorCode.MISSING_TOOL_CALL_ID,
                    "message": "工具调用ID缺失",
                    "retryable": False
                }, ensure_ascii=False),
                tool_call_id=None
            ))
            continue
        
        if decision == "deny":
            tool_messages.append(ToolMessage(
                content= json.dumps({
                    "error":True,
                    "code": ErrorCode.PERMISSION_DENIED,
                    "message":  f"当前角色 {role} 无权调用工具 {tool_name}",
                    "retryable": False
                }, ensure_ascii= False),
                tool_call_id = tool_call_id
            ))
            continue

        if decision == "require_approval":
                        
            approval = interrupt({
                "type" : "approval_required",
                "tool_name": tool_name,
                "tool_args": query,
                "tool_call_id": tool_call_id,
                "message": f"是否批准执行 {tool_name}？"
            })

            if isinstance(approval, dict):
                is_approved = approval.get("decision") == "APPROVED"
            else:
                is_approved = approval == "APPROVED"

            if not is_approved:
                tool_messages.append(ToolMessage(
                    content=json.dumps({
                        "error":True,
                        "code": ErrorCode.APPROVAL_DENIED,
                        "message": "用户拒绝了此操作",
                        "retryable": False
                    },ensure_ascii=False),
                    tool_call_id = tool_call_id
                ))
                continue

        if tool is None:
            tool_messages.append(ToolMessage(
                content=json.dumps({
                    "error": True,
                    "code": ErrorCode.UNKNOWN_TOOL,
                    "message": f"未知工具: {tool_name}",
                    "retryable": False
                }, ensure_ascii=False),
                tool_call_id=tool_call_id
            ))
            continue

        if not breaker.allow_request():
            tool_messages.append(ToolMessage(
                content=json.dumps({
                    "error": True,
                    "code": "CIRCUIT_OPEN",
                    "message": f"工具 {tool_name} 连续失败，断路器已跳闸，暂时不可用",
                    "retryable": False
                }, ensure_ascii=False),
                tool_call_id=tool_call_id
            ))
            print(f'工具 {tool_name} 连续失败，断路器已跳闸，暂时不可用')
            continue

        idempotency_key = build_idempotency_key(tool_name = tool_name, args = query)
        acquired, cached = await try_acquire(idempotency_key=idempotency_key, tool_name=tool_name)
        if not acquired:
            if cached is not None:
                # 已完成，直接返回缓存
                tool_messages.append(ToolMessage(
                    content=json.dumps(cached, ensure_ascii=False),
                    tool_call_id=tool_call_id
                ))
                print(f"已完成，直接返回缓存->{json.dumps(cached, ensure_ascii=False)}")
                continue
            else:
                # 前一次还在 PENDING 或 FAILED，拒绝重复执行
                tool_messages.append(ToolMessage(
                    content=json.dumps({
                        "error": True,
                        "code": "IDEMPOTENCY_IN_PROGRESS",
                        "message": f"工具 {tool_name} 正在执行或之前失败，请勿重复调用",
                        "retryable": False
                    }, ensure_ascii=False),
                    tool_call_id=tool_call_id
                ))
                print(f"工具 {tool_name} 正在执行或之前失败，请勿重复调用")
                continue

        try:
            raw = await tool.ainvoke(query)
            text = raw
            if isinstance(raw, list) and raw and isinstance(raw[0], dict):
                text = raw[0].get("text")

            if not isinstance(text, str) or not text.strip():
                tool_messages.append(ToolMessage(content=json.dumps(
                    {
                        "error": True, 
                        "code": ErrorCode.EMPTY_RESULT, 
                        "message": "工具返回为空", "retryable": False
                    }, 
                    ensure_ascii=False), tool_call_id=tool_call_id))
                breaker.record_failure()
                await save_result(idempotency_key=idempotency_key, result= {"error": '工具返回为空'}, status="FAILED")
                continue

            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                print(f"[tools_node] {tool_name} 返回非 JSON 文本: {text[:200]}")
                breaker.record_failure()
                await save_result(idempotency_key=idempotency_key, result= {"error": f"[tools_node] {tool_name} 返回非 JSON 文本: {text[:200]}"}, status="FAILED")
                tool_messages.append(ToolMessage(
                content=json.dumps({
                        "error": True,
                        "code": ErrorCode.INVALID_JSON,
                        "message": f"工具返回了非结构化文本: {text}",
                        "retryable": False
                    }, ensure_ascii=False),
                    tool_call_id=tool_call_id
                ))
                continue

            if isinstance(obj, dict) and obj.get("ok") is True:
                breaker.record_success()
                await save_result(idempotency_key=idempotency_key, result= obj.get("data"), status="COMPLETED")
                tool_messages.append(ToolMessage(content=json.dumps(obj.get("data"),ensure_ascii=False), tool_call_id=tool_call_id))
                continue

            error = obj.get("error",{})
            if error.get("retryable") is True:
                err_msg = error.get("message", str(error))
                err_code = error.get("code")
                if err_code == ErrorCode.SERVICE_UNAVAILABLE.value:
                    print(f"[DEBUG] 准备抛出异常，当前时间: {datetime.now()}")
                    raise ConnectionError(f"工具 {tool_name} 服务不可用: {err_msg}")
                else:
                    print(f"[DEBUG] 准备抛出异常，当前时间: {datetime.now()}")
                    raise TimeoutError(f"工具 {tool_name} 调用超时: {err_msg}")
                        
            tool_messages.append(ToolMessage(content=text, tool_call_id=tool_call_id))  

        except TimeoutError as e:
            breaker.record_failure()
            await save_result(idempotency_key=idempotency_key, result= {"error": str(e)}, status="FAILED")
            raise TimeoutError(f"工具 {tool_name}, 信息：{e}")
        except ConnectionError as e:
            breaker.record_failure()
            await save_result(idempotency_key=idempotency_key, result= {"error": str(e)}, status="FAILED")
            raise ConnectionError(f"工具 {tool_name}, 信息：{e}")
        except Exception as e:
            breaker.record_failure()
            await save_result(idempotency_key=idempotency_key, result= {"error": str(e)}, status="FAILED")
            # 其他所有异常（如 MCP TaskGroup 崩溃），内部消化，返回 ToolMessage
            tool_messages.append(ToolMessage(
                content=json.dumps({
                    "error": True,
                    "code": ErrorCode.EXECUTION_FAILED.value,
                    "message": str(e),
                    "retryable": False
                }, ensure_ascii=False),
                tool_call_id=tool_call_id
            ))
            continue
    return {"messages": tool_messages}

def _get_breaker(tool_name:str)-> CircuitBreaker:
    if tool_name not in _breakers:
        _breakers[tool_name] = CircuitBreaker()

    return _breakers[tool_name]