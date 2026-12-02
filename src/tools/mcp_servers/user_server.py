# 用户信息 MCP Server
from mcp.server.fastmcp import FastMCP
import json
import sys
from pathlib import Path
from schemas import ErrorCode

# 当前文件在 src/tools/mcp_servers/，往上 3 层是项目根目录
PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT))

from src.tools.schemas.user import UserInput, SimpleUserOutput, FullUserOutput

mcp = FastMCP("UserServer", host="127.0.0.1", port=8002)

def _ok(data: dict) -> str:
    return json.dumps({"ok":True, "data": data}, ensure_ascii=False)

def _error(code:ErrorCode, message:str, retryable:bool) -> str:
    return json.dumps(
        {
            "ok": False, 
            "error":{ "code":code.value, "message": message, "retryable":retryable}
        }, ensure_ascii=False)

@mcp.tool()
async def get_user_info(params:UserInput) -> str:
    """根据用户ID查询。当需要确认用户身份、联系方式或账号状态时使用。"""

    try:
        raw = {
                "user_id": params.user_id,
                "user_name": "Hongyy",
                "email": "hongyy123@qq.com",
                "status": "active",
                "internal_field" : "this a internal field, that should be exclude from the result",
                "age":18,
                "gender":"man"
            }
        
        data = SimpleUserOutput(**raw) if params.detail_level == "basic" else FullUserOutput(**raw)
        return _ok(data.model_dump())
    except Exception as e:
        print(e)
        return "{}"
    

if __name__ == "__main__":
    mcp.run(transport="streamable-http")