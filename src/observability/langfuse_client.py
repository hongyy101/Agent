# Langfuse 初始化与 trace 封装
from langfuse.langchain import CallbackHandler

def get_langfuse_handler() -> CallbackHandler:
    return CallbackHandler()