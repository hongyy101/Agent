# 订单查询/取消 MCP Server
from mcp.server.fastmcp import FastMCP
import random
import json

mcp = FastMCP("OrderServer", host="127.0.0.1", port=8004)

def _ok(data: dict) -> str:
    return json.dumps({"ok":True, "data": data}, ensure_ascii=False)

@mcp.tool()
async def get_order(order_id: int):
    raw = {
        "order_id": order_id,
        "product_name": "Iphone 19 Pro Max",
        "amount": random.randint(1,10000),
        "status": "pending"
    }

    return _ok(raw)

if __name__ == "__main__":
    mcp.run(transport="streamable-http")