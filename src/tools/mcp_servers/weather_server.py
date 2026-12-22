import json
from mcp.server.fastmcp.server import FastMCP
from src.tools.mcp_servers.schemas import WeatherOutput, WeatherInput, ErrorCode
from tenacity import retry, stop_after_attempt,wait_exponential,retry_if_exception_type
from pydantic import ValidationError

mcp = FastMCP("WeatherServer", host="127.0.0.1", port=8001)
_call_count = 0

class UpstreamNetworkError(Exception):
    pass

def _ok(data: dict) -> str:
    result = { "ok" : True,  "data" : data }
    return json.dumps(result,ensure_ascii=False)

def _error(code:ErrorCode, message:str, retryable:bool)->str:

    result  = {
        "ok": False,
        "error": { 
            "code":code.value, 
            "message":message, 
            "retryable": retryable
        }
    }

    return json.dumps(result,ensure_ascii=False)

def _call_weather_api(city:str)-> dict:

    global _call_count
    _call_count = _call_count + 1

    if _call_count <= 2:
        print(f"[Server 内部] 第 {_call_count} 次请求上游 API 超时！")
        raise UpstreamNetworkError("连接天气服务超时")

    print(f"[Server 内部] 第 {_call_count} 次请求上游 API 成功！")
    raw = {
            "city" : city,
            "condition":"晴",
            "temperature_c" : 22,
            "humidity_pct" : 66
        }
    return raw

@mcp.tool()
@retry(
    stop = stop_after_attempt(3),
    wait = wait_exponential(multiplier=1, min=1, max=4),
    retry = retry_if_exception_type(UpstreamNetworkError),
    reraise = True
)
def fake_weather_http(params:WeatherInput) -> str:
    '''只有通过http外部API查询指定城市的实时天气。当用户询问任何城市或地区的天气、温度、下雨、晴天等气象信息时使用。参数 city 是城市名，如'北京'、'上海'。'''

    if params.city == "故障市":
        return _error(ErrorCode.SERVICE_UNAVAILABLE.value, "当前市的服务故障，请稍候再试！",True)

    if params.city == "超时市":
        return _error(ErrorCode.TIME_OUT.value, "连接天气服务超时，请稍候再试！",True)
    
    try:
        raw = _call_weather_api(params.city)
        result = WeatherOutput(**raw)
        return _ok(result.model_dump())
    except ValidationError as e:
        return _error(ErrorCode.EXECUTION_FAILED.value, f"上游天气接口返回的数据格式异常:: {e}", False)

if __name__ == "__main__":
    mcp.run(transport="streamable-http")