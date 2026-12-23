# Langfuse 初始化与 trace 封装
from langfuse.langchain import CallbackHandler
from langfuse import get_client

langfuse = get_client()

def get_langfuse_handler() -> CallbackHandler:
    return CallbackHandler()

def observe_span(name: str, input: dict | None = None, metadata:dict | None = None):
    return langfuse.start_as_current_observation(
        as_type="span",
        name=name,
        input=input,
        metadata=metadata or {},
    )