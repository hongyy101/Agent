from pydantic import BaseModel
from fastapi import HTTPException,Depends, APIRouter
from langchain_core.messages import HumanMessage
from src.security.jwt_auth import get_current_user_info, create_token
import uuid

router = APIRouter()

class ChatRequest(BaseModel):
    message:str
    thread_id:str = None

class UserRequest(BaseModel):
    user_id:str
    role:str

@router.post("/chat")
async def chat(request:ChatRequest, role:str = Depends(get_current_user_info)):

    from src.api.main import graph_instance,mcp_tools,mcp_tools_by_name

    if graph_instance is None:
        raise HTTPException(status_code=500, detail="Agent 尚未初始化")

    if role not in ["user","admin","guest"]:
        raise HTTPException(status_code=403, detail="无效角色")

    
    thread_id = request.thread_id or str(uuid.uuid4())

    print(mcp_tools)

    config ={
        "configurable": {
            "thread_id": thread_id,
            "role": role,
            "mcp_tools": mcp_tools,
            "mcp_tools_by_name": mcp_tools_by_name
        }
    }
    print("dddd")

    result = await graph_instance.ainvoke(
        {
            "messages":[HumanMessage(content=request.message)],"step_count": 0
        },
        config = config
    )

    return {
        "thread_id": thread_id,
        "role": role,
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