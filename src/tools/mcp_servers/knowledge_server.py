from mcp.server import FastMCP
from src.tools.vector_store import get_vector_store
from pydantic import BaseModel, Field
import json
from src.tools.mcp_servers.schemas import ErrorCode

mcp = FastMCP("KnowledgeService", host="127.0.0.1", port=8003)

class SearchInput(BaseModel):
    query:str = Field(description="要检索的问题或关键词", min_length=1)
    top_k:int = Field(description="返回最相关的片段数量", default=3, ge=1, le=10)
    department:str = Field(description="检索的部门范围。可选值：law_docs（法律法规）、tech_docs（技术文档）、hr（人事制度）、general（通用）。如果不确定，请先尝试 law_docs 或 general。", default="general")

class SearchResultItem(BaseModel):
    content:str
    source:str
    chunk_index:int = -1
    score:float = 0.0

class SearchOutput(BaseModel):
    query:str
    results:list[SearchResultItem]
    total:int

@mcp.tool()
async def search_docs(input:SearchInput)-> str:
    """搜索企业知识库。当用户询问产品文档、规则说明、内部知识等非 API 能回答的问题时使用。"""
    
     # 1. 打印模型实际传入的参数
    print(f"\n[DEBUG search_docs] 收到查询: query='{input.query}', department='{input.department}', top_k={input.top_k}")
    
    try:
        vector_store = await get_vector_store()
    except Exception as e:
        return json.dumps(
            {
                "ok":False,
                "error":{
                    "code": ErrorCode.VECTOR_STORE_UNAVAILABLE.value,
                    "message": f"向量库连接失败: {str(e)}",
                    "retryable": False
                }
            },
            ensure_ascii=False
        )

    filter = {"department": input.department}
    results = []

    try:
        results = await vector_store.asimilarity_search_with_score(
            filter=filter,
            query=input.query,
            k=input.top_k
        )
    except Exception as e:
        return json.dumps({
            "ok":False,
            "error":{
                "code":ErrorCode.SEARCH_FAILED.value,
                "message":f"检索执行失败: {str(e)}",
                "retryable":True
            }
        }, ensure_ascii= False)

    items = [
        SearchResultItem(
            content=doc.page_content,
            source=doc.metadata.get("source",""),
            chunk_index=doc.metadata.get("chunk_index",-1),
            score=float(score )
        )
        for doc, score  in results
    ]

    output = SearchOutput(
        query=input.query,
        total= len(items),
        results=items
    )

    final_json = json.dumps({"ok": True, "data": output.model_dump()}, ensure_ascii=False)
    print(f"[DEBUG search_docs] 返回给 Agent 的 JSON 前 200 字: {final_json[:200]}...")

    return final_json

if __name__ == "__main__":
    mcp.run(transport="streamable-http")