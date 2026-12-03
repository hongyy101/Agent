import asyncio
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.tools.vector_store import get_vector_store

async def main():
    file_path = "docs/labor_law.txt"
    with open(file_path,"r", encoding="utf-8") as f:
        raw_text = f.read()

        splitter = RecursiveCharacterTextSplitter(
            chunk_size = 512,
            chunk_overlap = 51,
            separators=["\n\n", "\n", ". ", " ", ""]
        )

        chunks = splitter.split_text(raw_text)
        print(f"[ingest] 切分完成，共 {len(chunks)} 个切片。")

        docs = [
            Document(
                page_content = chunk,
                metadata = {
                    "source": file_path, 
                    "department": "law_docs",
                    "chunk_index": i
                }
            )
            for i, chunk in enumerate(chunks)
        ]

        print("[ingest] 正在加载模型并写入数据库...")
        store = await get_vector_store()
        await store.aadd_documents(docs)        
        print("[ingest] ✅ 数据成功写入 Postgres！")

if __name__ == "__main__":
    asyncio.run(main())