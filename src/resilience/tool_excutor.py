import json
from src.tools.mcp_servers.schemas import ErrorCode
from src.resilience.tool_guard import get_breaker
from src.resilience.idempotency import save_result
from datetime import datetime

async def execute_tool(tool,
                       tool_name:str, 
                       tool_args:dict, 
                       idempotency_key:str)-> str:
    
    breaker = get_breaker(tool_name)

    async def _save(result, status):
        if idempotency_key:
            await save_result(idempotency_key, result, status)

    try:
        raw = await tool.ainvoke(tool_args)
        text = raw
        if isinstance(raw, list) and raw and isinstance(raw[0], dict):
            text = raw[0].get("text")

        if not isinstance(text, str) or not text.strip():
            breaker.record_failure()
            await _save(result= {"error": '工具返回为空'}, status="FAILED")
            return json.dumps(
                {
                    "error": True, 
                    "code": ErrorCode.EMPTY_RESULT, 
                    "message": "工具返回为空", "retryable": False
                }, 
                ensure_ascii=False)
           
        try:
            obj = json.loads(text)
        except json.JSONDecodeError:
            print(f"[tools_node] {tool_name} 返回非 JSON 文本: {text[:200]}")
            breaker.record_failure()
            await _save(result= {"error": f"[tools_node] {tool_name} 返回非 JSON 文本: {text[:200]}"}, status="FAILED")
            return json.dumps({
                    "error": True,
                    "code": ErrorCode.INVALID_JSON,
                    "message": f"工具返回了非结构化文本: {text}",
                    "retryable": False
                }, ensure_ascii=False)
        if isinstance(obj, dict) and obj.get("ok") is True:
            breaker.record_success()
            await _save(result= obj.get("data"), status="COMPLETED")
            return json.dumps(obj.get("data"),ensure_ascii=False)
      
        error = obj.get("error",{})
        if error.get("retryable") is True:
            err_msg = error.get("message", str(error))
            err_code = error.get("code")
            if err_code == ErrorCode.SERVICE_UNAVAILABLE.value:
                print(f"[DEBUG] 准备抛出异常，当前时间: {datetime.now()}")
                raise ConnectionError(f"工具 {tool_name} 服务不可用: {err_msg}")
            else:
                print(f"[DEBUG] 准备抛出异常，当前时间: {datetime.now()}")
                raise TimeoutError(f"工具 {tool_name} 调用超时: {err_msg}")                      
        return text  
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
        # 其他所有异常（如 MCP TaskGroup 崩溃），内部消化，返回 ToolMessage
        return json.dumps({
                "error": True,
                "code": ErrorCode.EXECUTION_FAILED.value,
                "message": str(e),
                "retryable": False
            }, ensure_ascii=False) 