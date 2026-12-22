@echo off
cd /d D:\Agent
echo Starting MCP Servers...

start "Weather Server" cmd /k "uv run python -m src.tools.mcp_servers.weather_server"
start "User Server" cmd /k "uv run python -m src.tools.mcp_servers.user_server"
start "Knowledge Server" cmd /k "uv run python -m src.tools.mcp_servers.knowledge_server"
start "Order Server" cmd /k "uv run python -m src.tools.mcp_servers.order_server"

echo All MCP Servers started in separate windows.