import asyncio
from langchain_text_splitters import RecursiveCharacterTextSplitter, MarkdownHeaderTextSplitter
from langchain_core.documents import Document
from src.tools.vector_store import get_vector_store

async def main():
    department = "general"
    file_path = "docs/learning-progess.md"
    with open(file_path,"r", encoding="utf-8") as f:
        raw_text = f.read()

        markdown_splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=[
                ("#", "h1"),
                ("##", "h2"),
                ("###", "h3")
            ],
            strip_headers=False
        )

        splitter = RecursiveCharacterTextSplitter(
                        chunk_size = 512,
                        chunk_overlap = 51,
                        separators=["\n\n", "\n", ". ", " ", ""]
                    )
        
        structure_docs = markdown_splitter.split_text(raw_text)

        docs = []
        for structure_doc in structure_docs:
            sub_chunks = splitter.split_text(structure_doc.page_content)
            for i, chunk in enumerate(sub_chunks):
                docs.append(
                    Document(
                            page_content = chunk,
                            metadata = {
                                "source": file_path, 
                                "department": department,
                                "chunk_index": i,
                                **structure_doc.metadata
                            }
                        )
                )
                
        print("[ingest] 正在加载模型并写入数据库...")
        store = await get_vector_store()
        await store.aadd_documents(docs)        
        print("[ingest] ✅ 数据成功写入 Postgres！")

if __name__ == "__main__":
    asyncio.run(main())