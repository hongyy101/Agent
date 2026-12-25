from fastapi import HTTPException
from src.hitl.schemas import AgentAuditLogCreate, ApprovalTicketCreate
from src.hitl.interrupt_handler import resume_graph,get_interrupt_into
from fastapi.requests import Request
from src.security.jwt_auth import CurrentUser
from src.hitl.approval_store import ApprovalTicketRepository, AgentAuditLogRespository
from langchain_core.messages import ToolMessage
from src.tools.mcp_servers.schemas import ErrorCode
import json
import asyncio
from datetime import datetime, timedelta, timezone


def _reply_text(result: dict) -> str:
    messages = result.get("messages") or []
    if not messages:
        return ""
    content = getattr(messages[-1], "content", "")
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)

def _exception_error(exc: Exception) -> dict:
    return {
        "error": True,
        "code": ErrorCode.EXECUTION_FAILED.value,
        "message": str(exc),
        "retryable": False,
    }

def _find_tool_outcome(result: dict, tool_call_id: str) -> tuple[bool, dict | None]:
    for message in reversed(result.get("messages") or []):
        if not isinstance(message, ToolMessage) or message.tool_call_id != tool_call_id:
            continue
        if message.status != "error":
            return True, None
        try:
            error = json.loads(message.content)
        except (TypeError, json.JSONDecodeError):
            error = None

        if not isinstance(error, dict):
            error = {"error": True, "message": str(message.content)}

        error.setdefault("error", True)
        error.setdefault("code", ErrorCode.EXECUTION_FAILED.value)
        error.setdefault("message", "工具执行失败")
        return True, error
    
    return False, None


async def _create_next_ticket(thread_id: str, requester: str, interrupt_info: dict) -> int:
    repository = ApprovalTicketRepository()
    return await repository.create_ticket(ApprovalTicketCreate(
        thread_id=thread_id,
        tool_args=json.dumps(interrupt_info.get("tool_args"), ensure_ascii=False),
        tool_name=interrupt_info.get("tool_name"),
        tool_call_id=interrupt_info.get("tool_call_id"),
        requester=requester,
        status="PENDING",
        expires_at=datetime.now() + timedelta(minutes=5),
        trace_id=interrupt_info.get("last_trace_id")
    ))


async def process_approval_core(request: Request, 
                                decision:str,
                                thread_id:str,
                                user: CurrentUser,
                                ticket_id:int):
    """统一的审批处理核心逻辑：更新工单 -> 唤醒图 -> 写审计"""

    requester = user.user_id
    ticket_repository = ApprovalTicketRepository()
    ticket = await ticket_repository.get_ticket_by_id(ticket_id = ticket_id)
    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在或已处理")
    if ticket.status != "PENDING":
            raise HTTPException(status_code=400, detail="工单已被处理")
    
    requester = ticket.requester
    graph_instance = request.app.state.graph_instance

    config = {
            "configurable" : {
                "thread_id": thread_id,
                "role": user.role,
                "mcp_tools": request.app.state.mcp_tools,
                "mcp_tools_by_name": request.app.state.mcp_tools_by_name
            }
        }
    
    interrupt_into = await get_interrupt_into(graph_instance=graph_instance, config=config)
    print(f"拿当前挂起的工具信息{interrupt_into}")

    if not interrupt_into:
        raise HTTPException(status_code=400, detail="当前没有需要审批的操作，或已处理完毕。")

    if decision == "APPROVED":
        accepted_status = "EXECUTING"
    elif decision == "REJECTED":
        accepted_status = "REJECTING"
    else:
        raise HTTPException(status_code=422, detail="无效的审批决定")
    
    updated = await ticket_repository.update_ticket_status(
            ticket_id=ticket_id,
            status=accepted_status,
            expected_status="PENDING",
        )
    if not updated:
        raise HTTPException(status_code=409, detail="该工单已被其他人处理，请刷新页面")

    audit_repository = AgentAuditLogRespository()
    log = AgentAuditLogCreate(
            thread_id=thread_id,
            operator=user.user_id,
            role=user.role,
            tool_name=interrupt_into.get("tool_name"),
            tool_call_id=interrupt_into.get("tool_call_id"),
            decision=decision,
            tool_args=interrupt_into.get("tool_args"),
            latency_ms=int((datetime.now(timezone.utc) - ticket.created_at).total_seconds() * 1000),
            trace_id=interrupt_into.get("last_trace_id")
        )
    
    try:
        asyncio.create_task(audit_repository.insert_agent_audit_log(log=log))
    except Exception as e:
        print(f"[audit] 审计日志写入失败: {e}")

    if decision == "REJECTED":
        try:
            result = await resume_graph(graph_instance=graph_instance, config=config, decision=decision)
        except Exception as exc:
            error = _exception_error(exc)
            await ticket_repository.update_ticket_status(
                ticket_id=ticket_id,
                status="REJECTED",
                execution_result={"next_ticket_id": None, "error": error},
                expected_status="REJECTING",
            )

            return {
                "status": "rejected",
                "thread_id": thread_id,
                "ticket_id": ticket_id,
                "error": error,
                "reply": "",
            }

        next_interrupt_into = await get_interrupt_into(graph_instance=graph_instance, config=config)
        next_ticket_id = None
        if next_interrupt_into:
            next_ticket_id = await _create_next_ticket(thread_id, requester, next_interrupt_into)

        await ticket_repository.update_ticket_status(
            ticket_id=ticket_id,
            status="REJECTED",
            execution_result={"next_ticket_id": next_ticket_id},
            expected_status="REJECTING",
        )

        if next_interrupt_into:
            return {
                "status": "interrupted",
                "thread_id": thread_id,
                "ticket_id": next_ticket_id,
                "interrupt_info": next_interrupt_into,
            }
        
        return {
            "status": "completed",
            "thread_id": thread_id,
            "ticket_id": ticket_id,
            "reply": _reply_text(result),
        }

    try:
        result = await resume_graph(graph_instance=graph_instance, config=config, decision=decision)
    except Exception as exc:
        error = _exception_error(exc)
        await ticket_repository.update_ticket_status(
            ticket_id=ticket_id,
            status="EXECUTION_FAILED",
            execution_result={**error, "next_ticket_id": None},
            expected_status="EXECUTING",
        )
        
        return {
            "status": "execution_failed",
            "thread_id": thread_id,
            "ticket_id": ticket_id,
            "error": error,
            "reply": "",
        }

    reply = _reply_text(result)
    next_interrupt_into = await get_interrupt_into(graph_instance=graph_instance, config=config)
    next_ticket_id = None
    if next_interrupt_into:
        next_ticket_id = await _create_next_ticket(thread_id, requester, next_interrupt_into)

    found, tool_error = _find_tool_outcome(result, interrupt_into.get("tool_call_id"))
    if not found and not next_interrupt_into:
        tool_error = {
            "error": True,
            "code": ErrorCode.EXECUTION_FAILED.value,
            "message": "未找到本次工具调用的执行结果",
            "retryable": False,
        }

    if tool_error:
        await ticket_repository.update_ticket_status(
            ticket_id=ticket_id,
            status="EXECUTION_FAILED",
            execution_result={**tool_error, "next_ticket_id": next_ticket_id},
            expected_status="EXECUTING",
        )

        if next_interrupt_into:
            return {
                "status": "interrupted",
                "execution_status": "failed",
                "error": tool_error,
                "thread_id": thread_id,
                "ticket_id": next_ticket_id,
                "interrupt_info": next_interrupt_into,
            }
        return {
            "status": "execution_failed",
            "thread_id": thread_id,
            "ticket_id": ticket_id,
            "error": tool_error,
            "reply": reply,
        }

    await ticket_repository.update_ticket_status(
        ticket_id=ticket_id,
        status="COMPLETED",
        execution_result={
            "reply": reply if not next_interrupt_into else "",
            "next_ticket_id": next_ticket_id,
        },
        expected_status="EXECUTING",
    )

    if next_interrupt_into:
        return {
            "status": "interrupted",
            "thread_id": thread_id,
            "ticket_id": next_ticket_id,
            "interrupt_info": next_interrupt_into
        }

    return {
        "status": "completed",
        "thread_id": thread_id,
        "ticket_id": ticket_id,
        "reply": reply or "执行完成"
    }
