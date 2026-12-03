import os
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from langchain_postgres import PGEngine, PGVectorStore
from langchain_huggingface import HuggingFaceEmbeddings

from dotenv import load_dotenv
load_dotenv()

CONNECT_STRING = os.getenv("VECTOR_DB_URL")
TABLE_NAME = "knowledge_docs"
VECTOR_SIZE = 1024

_embedding = None
_pg_engin = None
_vector_store = None

def get_embedding()->HuggingFaceEmbeddings:
    global _embedding
    if _embedding is not None:
        return _embedding

    _embedding = HuggingFaceEmbeddings(
        model_name = "BAAI/bge-large-zh-v1.5",
        model_kwargs = {"device": "cpu"},
        encode_kwargs = {"normalize_embeddings": True}
    )
    return _embedding

async def get_vector_store()-> PGVectorStore:
    global _vector_store, _pg_engin, _embedding
    if _vector_store is not None:
        return _vector_store

    _pg_engin = PGEngine.from_connection_string(url=CONNECT_STRING)
    _vector_store = await PGVectorStore.create(
        engine= _pg_engin,
        embedding_service= get_embedding(),
        table_name= TABLE_NAME
    )

    return _vector_store