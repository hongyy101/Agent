from fastapi import HTTPException
from src.hitl.schemas import AgentAuditLogCreate
from src.hitl.interrupt_handler import resume_graph,get_interrupt_into
from fastapi.requests import Request
from src.security.jwt_auth import CurrentUser
from src.hitl.approval_store import ApprovalTicketRepository, AgentAuditLogRespository

async def process_approval_core(request: Request, 
                                decision:str,
                                thread_id:str,
                                user: CurrentUser,
                                ticket_id:int = None):
    """统一的审批处理核心逻辑：更新工单 -> 唤醒图 -> 写审计"""
    
    graph_instance = request.app.state.graph_instance

    config = {
            "configurable" : {
                "thread_id": thread_id,
                "role": user.role,
                "mcp_tools": request.app.state.mcp_tools,
                "mcp_tools_by_name": request.app.state.mcp_tools_by_name
            }
        }
    
    # 1. 拿当前挂起的工具信息
    tool_info = await get_interrupt_into(graph_instance=graph_instance, config=config)
    print(f"拿当前挂起的工具信息{tool_info}")

    if not tool_info:
        raise HTTPException(status_code=400, detail="当前没有需要审批的操作，或已处理完毕。")

    # 2. 恢复图执行
    result = await resume_graph(graph_instance=graph_instance, config=config, decision=decision)

    # 3. 写审计日志
    audit_repository = AgentAuditLogRespository()
    log = AgentAuditLogCreate(
            thread_id=thread_id,
            operator=user.user_id,
            role=user.role,
            tool_name=tool_info.get("tool_name"),
            tool_call_id=tool_info.get("tool_call_id"),
            decision=decision,
            tool_args=tool_info.get("tool_args")
        )
    
    try:
        await audit_repository.insert_agent_audit_log(log=log)
    except Exception as e:
        print(f"[audit] 审计日志写入失败: {e}")

    # 4. 更新工单状态
    if ticket_id:
        ticket_repository =  ApprovalTicketRepository()
        ticket = await ticket_repository.get_ticket_by_id(ticket_id = ticket_id)
        if ticket:  
            await ticket_repository.update_ticket(ticket_id = ticket_id, status = decision)
        else:
            raise HTTPException(status_code = 404, detail="工单不存在或已处理")    

    # 5. 检查是否还有下一个挂起（多工具并发）
    next_tool_info = await get_interrupt_into(graph_instance=graph_instance, config=config)
    if next_tool_info:
        return {
            "status": "interrupted",
            "thread_id": thread_id,
            "interrupt_info": next_tool_info
        }

    return {
        "status": "completed",
        "reply": result["messages"][-1].content if result.get("messages") else "执行完成"
    }