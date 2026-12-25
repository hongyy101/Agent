# FastAPI 审批页面路由
from fastapi import Depends, HTTPException, Request, APIRouter
from src.hitl.schemas import AgentAuditLogResponse, ApprovalRequest, ApprovalTicketRequest
from src.security.jwt_auth import CurrentUser, get_current_user_info
from src.hitl.approval_store import AgentAuditLogRespository, ApprovalTicketRepository
from src.hitl.approval_service import process_approval_core

approval_router = APIRouter()

@approval_router.post("/approval")
async def approval(request: Request, 
                   approvalRequest:ApprovalRequest, 
                   user: CurrentUser = Depends(get_current_user_info))-> dict:
    
    return await process_approval_core(
        request=request,
        decision=approvalRequest.decision,
        user=user,
        ticket_id=approvalRequest.ticket_id,
        thread_id=approvalRequest.thread_id)

@approval_router.post("/tickets/{ticket_id}/approve")
async def approve_ticket(ticket_id:int, 
                        body: ApprovalTicketRequest, 
                        request: Request, 
                        user:CurrentUser = Depends(get_current_user_info)):

    await process_approval_core(
        request=request,
        decision=body.decision,
        thread_id=body.thread_id,
        user=user,
        ticket_id=ticket_id)

@approval_router.get("/audit_logs")
async def get_audit_logs(thread_id:str | None = None,
                        tool_name:str | None = None,
                        decision:str | None = None,
                        operator:str | None = None,
                        limit:int = 10, 
                        user: CurrentUser = Depends(get_current_user_info))-> list[AgentAuditLogResponse]:
    repository = AgentAuditLogRespository() 
    return await repository.get_recent_logs(thread_id=thread_id,
                                            tool_name=tool_name,
                                            decision=decision,
                                            operator=operator,
                                            limit=limit)

@approval_router.get("/tickets/pending")
async def get_pending_tickets(user: CurrentUser = Depends(get_current_user_info)):
    repository = ApprovalTicketRepository()
    return await repository.get_pending_tickets()

@approval_router.get("/ticket-status/{ticket_id}")
async def get_ticket_status(ticket_id:int)-> dict:
    repository = ApprovalTicketRepository()
    ticket = await repository.get_ticket_by_id(ticket_id=ticket_id)

    if not ticket:
        raise HTTPException(status_code=404, detail="工单不存在")

    return {
            "ticket_id": ticket.id,
            "thread_id": ticket.thread_id,
            "status": ticket.status,
            "execution_result": ticket.execution_result,
        }
