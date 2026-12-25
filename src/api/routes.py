from pydantic import BaseModel
from fastapi import HTTPException,Depends, APIRouter, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
from src.security.jwt_auth import CurrentUser, get_current_user_info, create_token
from src.hitl.schemas import ApprovalTicketCreate
from src.hitl.approval_routes import approval_router
from src.hitl.approval_store import ApprovalTicketRepository
from src.hitl.interrupt_handler import get_interrupt_into
import uuid
import json
from datetime import datetime, timedelta

router = APIRouter()
router.include_router(approval_router)

class ChatRequest(BaseModel):
    message:str
    thread_id:str = None

class UserRequest(BaseModel):
    user_id:str
    role:str

@router.post("/chat")
async def chat(request: Request, chatRequest: ChatRequest, user: CurrentUser = Depends(get_current_user_info)):
    if request.app.state.graph_instance is None:
        raise HTTPException(status_code=500, detail="Agent 尚未初始化")

    if user.role not in ["user", "admin", "guest"]:
        raise HTTPException(status_code=403, detail="无效角色")

    graph_instance = request.app.state.graph_instance
    thread_id = chatRequest.thread_id or str(uuid.uuid4())

    config = {
        "configurable": {
            "thread_id": thread_id,
            "role": user.role,
            "mcp_tools": request.app.state.mcp_tools,
            "mcp_tools_by_name": request.app.state.mcp_tools_by_name
        }
    }
   
    result = await graph_instance.ainvoke(
        {
            "messages": [HumanMessage(content=chatRequest.message)],
            "step_count": 0
        },
        config=config
    )

    interrupt_info = await get_interrupt_into(graph_instance, config)
    
    # 检查是否被 interrupt 挂起
    if interrupt_info:
       
        # 自动生成审批工单
        try:
            ticket_repository = ApprovalTicketRepository()
            ticket_id = await ticket_repository.create_ticket(ApprovalTicketCreate(
                thread_id=thread_id,
                tool_args=json.dumps(interrupt_info.get("tool_args"), ensure_ascii = False), 
                tool_name=interrupt_info.get("tool_name"),
                tool_call_id=interrupt_info.get("tool_call_id"),
                requester=user.user_id,
                status="PENDING",
                expires_at=datetime.now() + timedelta(minutes=5),
                trace_id=interrupt_info.get("last_trace_id")
            ))
        except Exception as e:
            print(f"[approval ticket] 工单生成失败: {e}")

        trace_id = result.get("last_trace_id") or interrupt_info.get("last_trace_id")
        return {
            "thread_id": thread_id,
            "ticket_id":ticket_id,
            "status": "interrupted",
            "interrupt_info": interrupt_info,
            "role": user.role,
            "trace_id": trace_id,
            "message": "操作已挂起"
        }

    # 正常完成
    return {
        "thread_id": thread_id,
        "status": "completed",
        "role": user.role,
        "reply": result["messages"][-1].content,
        "trace_id": result.get("last_trace_id")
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

@router.get("/")
def index()->str:
    return "hongyy"

@router.post("/create_token")
async def create_token_endpoint(request: UserRequest)->str:
    try:
        token = await create_token(user_id = request.user_id, role= request.role)
        return token
    except Exception as e:
        print(e)
        raise