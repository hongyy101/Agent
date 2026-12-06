@echo off
cd D:\AgentStudy
echo Starting MCP Servers...

start "Weather Server" cmd /k "uv run python -m src.tools.mcp_servers.weather_server"
start "User Server" cmd /k "uv run python -m src.tools.mcp_servers.user_server"
start "Knowledge Server" cmd /k "uv run python -m src.tools.mcp_servers.knowledge_server"

echo All MCP Servers started in separate windows.
pause