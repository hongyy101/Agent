from pydantic import BaseModel
from fastapi import HTTPException,Depends, APIRouter, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from src.security.jwt_auth import CurrentUser, get_current_user_info, create_token
from src.repository.dto.agent_audit_log_response import AgentAuditLogResponse
from src.repository.dto.agent_audit_log_create import AgentAuditLogCreate
from src.repository.dto.approval_ticket_create import ApprovalTicketCreate
from src.repository.agent_audit_log_repository import AgentAuditLogRespository
from src.repository.approval_ticket_repository import ApprovalTicketRepository
import uuid
import json

router = APIRouter()

class ChatRequest(BaseModel):
    message:str
    thread_id:str = None

class UserRequest(BaseModel):
    user_id:str
    role:str

class ApprovalRequest(BaseModel):
    thread_id:str
    decision:str

class ApprovalTicketRequest(BaseModel):
    decision:str

@router.post("/chat")
async def chat(request: Request, chatRequest: ChatRequest, user: CurrentUser = Depends(get_current_user_info)):
    if request.app.state.graph_instance is None:
        raise HTTPException(status_code=500, detail="Agent 尚未初始化")

    if user.role not in ["user", "admin", "guest"]:
        raise HTTPException(status_code=403, detail="无效角色")

    thread_id = chatRequest.thread_id or str(uuid.uuid4())

    config = {
        "configurable": {
            "thread_id": thread_id,
            "role": user.role,
            "mcp_tools": request.app.state.mcp_tools,
            "mcp_tools_by_name": request.app.state.mcp_tools_by_name
        }
    }
   
    result = await request.app.state.graph_instance.ainvoke(
        {
            "messages": [HumanMessage(content=chatRequest.message)],
            "step_count": 0
        },
        config=config
    )

    snapshot = await request.app.state.graph_instance.aget_state(config)
    
    # 检查是否被 interrupt 挂起
    if snapshot.next:
        interrupt_info = snapshot.tasks[0].interrupts[0].value

        # 自动生成审批工单
        try:
            ticket_repository = ApprovalTicketRepository()
            await ticket_repository.create_ticket(ApprovalTicketCreate(
                thread_id=thread_id,
                tool_args=json.dumps(interrupt_info.get("tool_args"), ensure_ascii = False), 
                tool_name=interrupt_info.get("tool_name"),
                tool_call_id=interrupt_info.get("tool_call_id"),
                requester=user.user_id,
                status="PENDING"
            ))
        except Exception as e:
            print(f"[approval ticket] 工单生成失败: {e}")

        return {
            "thread_id": thread_id,
            "status": "interrupted",
            "interrupt_info": interrupt_info,
            "role": user.role,  # 👈 关键：必须带上角色，前端才能判断是环内还是带外
            "message": "操作已挂起"
        }

    # 正常完成
    return {
        "thread_id": thread_id,
        "status": "completed",
        "role": user.role,
        "reply": result["messages"][-1].content
    }

@router.post("/chat_stream")
async def chat_stream(request: Request, body: ChatRequest, user: CurrentUser = Depends(get_current_user_info))-> StreamingResponse:
    if not user or user.role not in ["admin","user","guest"]:
        raise HTTPException(403, detail="用户角色无效")
    
    graph_instance = request.app.state.graph_instance
    mcp_tools = request.app.state.mcp_tools
    mcp_tools_by_name = request.app.state.mcp_tools_by_name

    thread_id = body.thread_id or str(uuid.uuid4())

    config = {
        "configurable": {
            "thread_id": thread_id,
            "role": user.role,
            "mcp_tools": mcp_tools,
            "mcp_tools_by_name": mcp_tools_by_name
        }
    }

    async def event_generator():
        try:
            async for event in graph_instance.astream_events(
                {
                    "messages":[HumanMessage(content=body.message)],
                    "step_count":0
                },
                config = config,
                version = "v2"
            ):
                kind = event["event"]
                if kind == "on_chat_model_stream":
                    content = event["data"]["chunk"].content
                    if content:
                        payload = {
                            "type":"text",
                            "content": content
                        }
                        yield f"data: {json.dumps(payload,ensure_ascii=False)}\n\n"
                elif kind == "on_tool_start":
                    payload = {
                        "type":"on_tool_start",
                        "tool":event.get("name","")
                    }
                    yield f"data: {json.dumps(payload,ensure_ascii=False)}\n\n"
                elif kind == "on_tool_end":
                    payload = {
                        "type":"on_tool_end"
                    }
                    yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

            yield f"data: [DONE]\n\n"
        except Exception as e:
            payload = {
                "type":"error",
                "message":str(e)
            }
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
    
    return StreamingResponse(event_generator(), media_type="text/event-stream")

@router.post("/approval")
async def approval(request: Request, approvalRequest:ApprovalRequest, user: CurrentUser = Depends(get_current_user_info))-> dict:
    graph_instance = request.app.state.graph_instance
   
    config = {
        "configurable" : {
            "thread_id": approvalRequest.thread_id,
            "role": user.role,
            "mcp_tools": request.app.state.mcp_tools,
            "mcp_tools_by_name": request.app.state.mcp_tools_by_name
        }
    }

    snapshot = await graph_instance.aget_state(config)
    tool_info = None
    if snapshot.tasks and snapshot.tasks[0].interrupts:
        tool_info = snapshot.tasks[0].interrupts[0].value

    result = await graph_instance.ainvoke(
        Command(resume=approvalRequest.decision),
        config = config
    )

    if tool_info:
        try:
            repository = AgentAuditLogRespository()
            log = AgentAuditLogCreate(
                thread_id = approvalRequest.thread_id,
                operator = user.user_id,
                role = user.role,
                tool_name = tool_info.get("tool_name"),
                tool_call_id = tool_info.get("tool_call_id"),
                decision = approvalRequest.decision,
                tool_args = tool_info.get("tool_args"))
            await repository.insert_agent_audit_log(log)
            print(f"[audit] 已记录: {log.tool_name} -> {log.decision}")
        except Exception as e:
            print(f"[audit] 审计日志写入失败: {e}")
    else:
        print("tool_info is null")

    # 再次检查是否还有新的中断
    snapshot = await graph_instance.aget_state(config)
    if snapshot.next:
      return {
                  "thread_id": approvalRequest.thread_id,
                  "status": "interrupted",
                  "interrupt_info": snapshot.tasks[0].interrupts[0].value if snapshot.tasks else None
              }  

    return {
        "status": "completed",
        "reply": result["messages"][-1].content
    }

@router.get("/")
def index()->str:
    return "hongyy"

@router.get("/audit_logs")
def get_audit_logs(limit:int = 10, user: CurrentUser = Depends(get_current_user_info))-> list[AgentAuditLogResponse]:
    repository = AgentAuditLogRespository() 
    return repository.get_recent_logs(limit)

@router.get("/tickets/pending")
async def get_pending_tickets(role: str = Depends(get_current_user_info)):
    repository = ApprovalTicketRepository()
    return await repository.get_pending_tickets()

@router.post("/tickets/{ticket_id}/approve")
async def approve_ticket(ticket_id:int, body: ApprovalTicketRequest, request: Request, user:CurrentUser = Depends(get_current_user_info)):
    granph_instance = request.app.state.graph_instance
    mcp_tools_by_name = request.app.state.mcp_tools_by_name
    mcp_tools = request.app.state.mcp_tools

    repository =  ApprovalTicketRepository()
    ticket = await repository.get_ticket_by_id(ticket_id = ticket_id)
    if ticket:  
        config = {
            "configurable" : {
                "thread_id": ticket.thread_id,
                "role": user.role,
                "mcp_tools": mcp_tools,
                "mcp_tools_by_name": mcp_tools_by_name
            }
        }

        await granph_instance.ainvoke(Command(resume=body.decision), config=config)
        await repository.update_ticket(ticket_id = ticket_id, status = body.decision)
        return {"status": "success", "ticket_status": body.decision}
    else:
        raise HTTPException(status_code = 404, detail="工单不存在或已处理")

@router.post("/create_token")
async def create_token_endpoint(request: UserRequest)->str:
    try:
        token = await create_token(user_id = request.user_id, role= request.role)
        return token
    except Exception as e:
        print(e)
        raise