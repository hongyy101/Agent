import asyncio
import httpx
import uuid

async def chat(message, token, label):
    thread_id = str(uuid.uuid4())  # 每个请求独立 thread
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "http://127.0.0.1:8080/chat",
            json={"thread_id": thread_id, "message": message},
            headers={"Authorization": f"Bearer {token}"}
        )
        print(f"[{label}] 状态码: {resp.status_code}, 响应: {resp.text[:200]}")

async def main():
    token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyIiwicm9sZSI6InVzZXIiLCJleHAiOjE3OTc0MDM5MDF9.33fbMEdzwTjcP-8RohutVHroIBqbV2G72BQwowSdaXg"

    # 连续 3 次触发 fake_weather 失败，让断路器跳闸
    for i in range(1, 4):
        await chat("一定要通过http的方式查询今天阳江的天气怎么样", token, f"请求{i}")

    # 第 4 次应该直接返回 CIRCUIT_OPEN
    await chat("一定要通过http的方式查询今天深圳的天气怎么样", token, "请求4-跳闸后")

    # 等 30 秒，让断路器进入 Half-Open
    print("等待 35 秒，让断路器进入 HALF_OPEN...")
    await asyncio.sleep(35)

    # 探测请求：如果 fake_weather 还是坏的，会探测失败重新 OPEN
    await chat("一定要通过http的方式查询今天广州的天气怎么样", token, "请求5-探测")

if __name__ == "__main__":
    asyncio.run(main())