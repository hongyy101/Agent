from fastapi import HTTPException
from src.hitl.schemas import AgentAuditLogCreate, ApprovalTicketCreate
from src.hitl.interrupt_handler import resume_graph,get_interrupt_into
from fastapi.requests import Request
from src.security.jwt_auth import CurrentUser
from src.hitl.approval_store import ApprovalTicketRepository, AgentAuditLogRespository
import json
from datetime import datetime, timedelta

async def process_approval_core(request: Request, 
                                decision:str,
                                thread_id:str,
                                user: CurrentUser,
                                ticket_id:int = None):
    """统一的审批处理核心逻辑：更新工单 -> 唤醒图 -> 写审计"""

    # 1. 更新工单状态
    if ticket_id:
        ticket_repository =  ApprovalTicketRepository()
        ticket = await ticket_repository.get_ticket_by_id(ticket_id = ticket_id)
        if ticket:  
           updated = await ticket_repository.update_ticket(ticket_id = ticket_id, status = decision)
           if not updated:
               raise HTTPException(status_code=409, detail="该工单已被其他人处理，请刷新页面")
        else:
            raise HTTPException(status_code = 404, detail="工单不存在或已处理")    
    
    graph_instance = request.app.state.graph_instance

    config = {
            "configurable" : {
                "thread_id": thread_id,
                "role": user.role,
                "mcp_tools": request.app.state.mcp_tools,
                "mcp_tools_by_name": request.app.state.mcp_tools_by_name
            }
        }
    
    # 2. 拿当前挂起的工具信息
    interrupt_into = await get_interrupt_into(graph_instance=graph_instance, config=config)
    print(f"拿当前挂起的工具信息{interrupt_into}")

    if not interrupt_into:
        raise HTTPException(status_code=400, detail="当前没有需要审批的操作，或已处理完毕。")

    # 3. 恢复图执行
    result = await resume_graph(graph_instance=graph_instance, config=config, decision=decision)

    # 4. 写审计日志
    audit_repository = AgentAuditLogRespository()
    log = AgentAuditLogCreate(
            thread_id=thread_id,
            operator=user.user_id,
            role=user.role,
            tool_name=interrupt_into.get("tool_name"),
            tool_call_id=interrupt_into.get("tool_call_id"),
            decision=decision,
            tool_args=interrupt_into.get("tool_args")
        )
    
    try:
        await audit_repository.insert_agent_audit_log(log=log)
    except Exception as e:
        print(f"[audit] 审计日志写入失败: {e}")

    # 5. 检查是否还有下一个挂起（多工具并发）
    next_interrupt_into = await get_interrupt_into(graph_instance=graph_instance, config=config)
    if next_interrupt_into:

        repository = ApprovalTicketRepository()
        new_ticket_id = await repository.create_ticket(ApprovalTicketCreate(
            thread_id=thread_id,
            tool_args=json.dumps(next_interrupt_into.get("tool_args"),ensure_ascii=False),
            tool_name=next_interrupt_into.get("tool_name"),
            tool_call_id=next_interrupt_into.get("tool_call_id"),
            requester=user.user_id,
            status="PENDING",
            expires_at=datetime.now() + timedelta(minutes=5)
        ))

        return {
            "status": "interrupted",
            "thread_id": thread_id,
            "ticket_id": new_ticket_id,
            "interrupt_info": next_interrupt_into
        }

    return {
        "status": "completed",
        "reply": result["messages"][-1].content if result.get("messages") else "执行完成"
    }