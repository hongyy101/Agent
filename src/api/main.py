from dotenv import load_dotenv
load_dotenv()

from contextlib import asynccontextmanager
from fastapi import FastAPI
from src.agent.checkpointer import get_checkpointer
from src.agent.graph import build_react_graph
from src.tools.client import load_tools_resilient
from src.api.routes import router
from src.hitl.timeout_worker import scan_and_timeout_tickets
import asyncio

@asynccontextmanager
async def lifespan(app: FastAPI):
    check_pointer = await get_checkpointer()
    app.state.graph_instance = build_react_graph(checkpointer=check_pointer)

    print("[API] 正在加载 MCP 工具...")
    try:
        app.state.mcp_tools = await load_tools_resilient()
        app.state.mcp_tools_by_name = {tool.name : tool for tool in app.state.mcp_tools }            
    except:
        app.state.mcp_tools = []
        app.state.mcp_tools_by_name = {}

    timeout_task = asyncio.create_task(
        scan_and_timeout_tickets(
            app.state.graph_instance,
            app.state.mcp_tools,
            app.state.mcp_tools_by_name
        )
    )

    print("[API] Agent 初始化完成！")
    yield

    timeout_task.cancel()
    print("[API] 正在关闭应用...")

app = FastAPI(title="Agent App", lifespan=lifespan, debug=True)
app.include_router(router)