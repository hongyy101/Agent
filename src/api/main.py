from dotenv import load_dotenv
load_dotenv()

from contextlib import asynccontextmanager
from fastapi import FastAPI
from src.agent.checkpointer import get_checkpointer
from src.agent.graph import build_react_graph
from src.tools.client import load_tools_resilient
from src.api.routes import router

graph_instance = None
mcp_tools = []
mcp_tools_by_name = {}

@asynccontextmanager
async def lifespan(app: FastAPI):
    global graph_instance, mcp_tools, mcp_tools_by_name
    check_pointer = await get_checkpointer()
    graph_instance = build_react_graph(checkpointer=check_pointer)

    print("[API] 正在加载 MCP 工具...")
    try:
        mcp_tools = await load_tools_resilient()
        mcp_tools_by_name = {tool.name : tool for tool in mcp_tools }            
    except:
        mcp_tools = []
        mcp_tools_by_name = {}

    print(mcp_tools_by_name)
    print("[API] Agent 初始化完成！")
    yield  # 必须加 yield
    print("[API] 正在关闭应用...")

app = FastAPI(title="Agent App", lifespan=lifespan, debug=True)
app.include_router(router)