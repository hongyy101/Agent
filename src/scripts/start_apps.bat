@echo off
cd /d D:\Agent
echo Starting MCP Servers...

start "UserApp" cmd /k "uv run streamlit run src/ui/app.py"
start "AdminApp" cmd /k "uv run streamlit run src/ui/admin_app.py"

echo All Apps started in separate windows.