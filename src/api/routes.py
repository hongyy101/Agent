from pydantic import BaseModel
from fastapi import HTTPException,Depends, APIRouter, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from src.security.jwt_auth import get_current_user_info, create_token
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

@router.post("/chat")
async def chat(request: Request, chatRequest:ChatRequest, role:str = Depends(get_current_user_info)):

    if request.app.state.graph_instance is None:
        raise HTTPException(status_code=500, detail="Agent 尚未初始化")

    if role not in ["user","admin","guest"]:
        raise HTTPException(status_code=403, detail="无效角色")

    thread_id = chatRequest.thread_id or str(uuid.uuid4())

    config ={
        "configurable": {
            "thread_id": thread_id,
            "role": role,
            "mcp_tools": request.app.state.mcp_tools,
            "mcp_tools_by_name": request.app.state.mcp_tools_by_name
        }
    }
   
    result = await request.app.state.graph_instance.ainvoke(
        {
            "messages":[HumanMessage(content=chatRequest.message)],"step_count": 0
        },
        config = config
    )

    snapshot = await request.app.state.graph_instance.aget_state(config)
    if snapshot.next:
        return {
            "thread_id": config.get("configurable",{}).get("thread_id"),
            "status": "interrupted",
            "interrupt_info": snapshot.tasks[0].interrupts[0].value if snapshot.tasks else None
        }

    return {
        "thread_id": thread_id,
        "role": role,
        "reply": result["messages"][-1].content
    }

@router.post("/chat_stream")
async def chat_stream(request: Request, body: ChatRequest, role:str = Depends(get_current_user_info))-> StreamingResponse:
    if not role or role not in ["admin","user","guest"]:
        raise HTTPException(403, detail="用户角色无效")
    
    graph_instance = request.app.state.graph_instance
    mcp_tools = request.app.state.mcp_tools
    mcp_tools_by_name = request.app.state.mcp_tools_by_name

    thread_id = body.thread_id or str(uuid.uuid4())

    config = {
        "configurable": {
            "thread_id": thread_id,
            "role": role,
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
async def approval(request: Request, approvalRequest:ApprovalRequest, role:str = Depends(get_current_user_info))-> dict:
    graph_instance = request.app.state.graph_instance
    config = {
        "configurable" : {
            "thread_id": approvalRequest.thread_id,
            "role": role,
            "mcp_tools": request.app.state.mcp_tools,
            "mcp_tools_by_name": request.app.state.mcp_tools_by_name
        }
    }

    result = await graph_instance.ainvoke(
        Command(resume=approvalRequest.decision),
        config = config
    )

    snapshot = await request.app.state.graph_instance.aget_state(config)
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

@router.post("/create_token")
async def create_token_endpoint(request: UserRequest)->str:
    try:
        token = await create_token(user_id = request.user_id, role= request.role)
        return token
    except Exception as e:
        print(e)
        raise