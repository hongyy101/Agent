# 用户信息 MCP Server
from mcp.server.fastmcp import FastMCP
import json
from src.tools.mcp_servers.schemas import DeleteUserInput, ErrorCode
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

@mcp.tool()
async def delete_user(input: DeleteUserInput)->str: 
    """删除指定用户。这是高风险操作，必须经过人工审批。"""
    
    return _ok({"status": "deleted", "user_id": input.user_id})

if __name__ == "__main__":
    mcp.run(transport="streamable-http")