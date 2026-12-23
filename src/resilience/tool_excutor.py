import json
from dataclasses import dataclass
from src.tools.mcp_servers.schemas import ErrorCode
from src.resilience.tool_guard import get_breaker
from src.resilience.idempotency import save_result
from datetime import datetime
from src.observability.langfuse_client import get_langfuse_handler

@dataclass(frozen=True)
class ToolExecutionResult:
    content: str
    is_error: bool = False


def _error_result(code: ErrorCode | str, message: str, retryable: bool = False) -> ToolExecutionResult:
    code_value = code.value if isinstance(code, ErrorCode) else code
    message = message or "工具执行失败"
    return ToolExecutionResult(
        content=json.dumps(
            {
                "error": True,
                "code": code_value,
                "message": message,
                "retryable": retryable,
            },
            ensure_ascii=False,
        ),
        is_error=True,
    )


async def execute_tool(tool,
                       tool_name:str, 
                       tool_args:dict, 
                       idempotency_key:str)-> ToolExecutionResult:
    
    breaker = get_breaker(tool_name)

    async def _save(result, status):
        if idempotency_key:
            await save_result(idempotency_key, result, status)

    try:
        raw = await tool.ainvoke(
            tool_args,
            config={
                "callbacks": [get_langfuse_handler()]
            })
        text = raw
        if isinstance(raw, list) and raw and isinstance(raw[0], dict):
            text = raw[0].get("text")

        if not isinstance(text, str) or not text.strip():
            breaker.record_failure()
            await _save(result= {"error": '工具返回为空'}, status="FAILED")
            return _error_result(ErrorCode.EMPTY_RESULT, "工具返回为空")
           
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            print(f"[tools_node] {tool_name} 返回非 JSON 文本: {text[:200]}")
            breaker.record_failure()
            await _save(result= {"error": f"[tools_node] {tool_name} 返回非 JSON 文本: {text[:200]}"}, status="FAILED")
            return _error_result(ErrorCode.INVALID_JSON, f"工具返回了非结构化文本: {text}")
        if isinstance(obj, dict) and obj.get("ok") is True:
            breaker.record_success()
            await _save(result= obj.get("data"), status="COMPLETED")
            return ToolExecutionResult(content=json.dumps(obj.get("data"), ensure_ascii=False))
      
        error = obj.get("error", {}) if isinstance(obj, dict) else {}
        if not isinstance(error, dict):
            error = {}
        if error.get("retryable") is True:
            err_msg = error.get("message", str(error))
            err_code = error.get("code")
            if err_code == ErrorCode.SERVICE_UNAVAILABLE.value:
                print(f"[DEBUG] 准备抛出异常，当前时间: {datetime.now()}")
                raise ConnectionError(f"工具 {tool_name} 服务不可用: {err_msg}")
            else:
                print(f"[DEBUG] 准备抛出异常，当前时间: {datetime.now()}")
                raise TimeoutError(f"工具 {tool_name} 调用超时: {err_msg}")                      
        breaker.record_failure()
        await _save(
            result={"error": error.get("message", text)},
            status="FAILED",
        )
        return _error_result(
            error.get("code", ErrorCode.EXECUTION_FAILED.value),
            error.get("message", text),
        )
    except TimeoutError as e:
        breaker.record_failure()
        await _save(result= {"error": str(e)}, status="FAILED")
        raise TimeoutError(f"工具 {tool_name}, 信息：{e}")
    except ConnectionError as e:
        breaker.record_failure()
        await _save(result= {"error": str(e)}, status="FAILED")
        raise ConnectionError(f"工具 {tool_name}, 信息：{e}")
    except Exception as e:
        breaker.record_failure()
        await _save(result= {"error": str(e)}, status="FAILED")
        return _error_result(ErrorCode.EXECUTION_FAILED, str(e))
