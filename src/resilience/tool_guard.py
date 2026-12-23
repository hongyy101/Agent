from src.resilience.circuit_breaker import CircuitBreaker
from src.resilience.idempotency import build_idempotency_key,try_acquire
from src.observability.langfuse_client import observe_span

_breakers: dict[str, CircuitBreaker] = {}

# 只读工具，不走幂等
READ_ONLY_TOOLS = {
    "fake_search", 
    "fake_weather", 
    "fake_weather_http",
    "get_user_info", 
    "search_docs"
}

def get_breaker(tool_name:str) -> CircuitBreaker:

    if tool_name not in _breakers:
        _breakers[tool_name] = CircuitBreaker(failure_threshold=3,recovery_timeout=30)

    return _breakers[tool_name]

async def acquire_execution(tool_name: str, tool_args: dict) -> tuple[bool, dict | None, str]:
    """
    返回是否需要允许执行工具 (是否允许执行, 缓存结果, idempotency_key)。
    - 断路器跳闸：False, None, None
    - 只读工具：True, None, None
    - 幂等已完成：False, cached, key
    - 幂等进行中/失败：False, None, key
    - 抢到执行权：True, None, key
    """
    with observe_span(name="acquire_execution", input=tool_args, metadata={"tool_name": tool_name, "args": tool_args}) as span:

        # 断路器跳闸
        breaker = get_breaker(tool_name)
        if not breaker.allow_request():
            print("断路器跳闸：False, None, None")
            span.update(output= {"result": "circuit_open"})
            return False, None, None

        # 只读工具
        if tool_name in READ_ONLY_TOOLS:
            print("只读工具，不走幂等：True, None, None")
            span.update(output= {"result": "read_only_skip_idempotency"})
            return True, None, None

        key = build_idempotency_key(tool_name=tool_name, args=tool_args)
        acquired, cached = await try_acquire(key,tool_name)

        if acquired:
            print("幂等抢锁成功，允许执行")
            span.update(output= {"result": "idempotency_acquired"})
            return True, None, key

        if cached is not None:
            print("幂等已完成，从缓存中直接返回")
            span.update(output= {"result": "idempotency_cache_hit"})
            return False, cached, key

        print("幂等进行中或失败，拒绝重复执行")
        span.update(output= {"result": "idempotency_in_progress"})
        return False, None, key