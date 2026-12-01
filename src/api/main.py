from dotenv import load_dotenv
load_dotenv()

from contextlib import asynccontextmanager
from fastapi import FastAPI,Header,HTTPException,Depends
from pydantic import BaseModel
from langchain_core.messages import HumanMessage
from src.agent.checkpointer import get_checkpointer
from src.agent.graph import build_react_graph
from src.security.jwt_auth import create_token,get_current_user_info
from src.tools.client import load_tools_resilient
import uuid

graph_instance = None
mcp_tools = None
mcp_tools_by_name = {}  # 工具名 -> Tool 对象的映射

@asynccontextmanager
async def lifespan(app: FastAPI):
    global graph_instance, mcp_tools, mcp_tools_by_name
    check_pointer = await get_checkpointer()
    graph_instance = build_react_graph(checkpointer=check_pointer)

    if mcp_tools is None:
        try:
            mcp_tools = await load_tools_resilient()
            mcp_tools_by_name = {tool.name : tool for tool in mcp_tools }
        except:
            mcp_tools = []
            mcp_tools_by_name = {}

    print("[API] Agent 初始化完成！")
    yield  # 必须加 yield
    print("[API] 正在关闭应用...")

app = FastAPI(title="Agent App", lifespan=lifespan, debug=True)

class ChatRequest(BaseModel):
    message:str
    thread_id:str = None

class UserRequest(BaseModel):
    user_id:str
    role:str

@app.post("/chat")
async def chat(request:ChatRequest, role:str = Depends(get_current_user_info)):
    if role not in ["user","admin","guest"]:
        raise HTTPException(status_code=403, detail="无效角色")

    thread_id = request.thread_id or str(uuid.uuid4())

    config ={
        "configurable": {
            "thread_id": thread_id,
            "role": role,
            "mcp_tools": mcp_tools,
            "mcp_tools_by_name": mcp_tools_by_name
        }
    }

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

@app.get("/")
def index()->str:
    return "hongyy"

@app.post("/create_token")
async def create_token_endpoint(request: UserRequest)->str:
    try:
        token = await create_token(user_id = request.user_id, role= request.role)
        return token
    except Exception as e:
        print(e)
        raise