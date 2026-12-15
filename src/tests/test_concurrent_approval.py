import asyncio
import httpx

async def approve(ticket_id, thread_id, token, label, decision):
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(
            "http://127.0.0.1:8080/approval",
            json={"thread_id": thread_id, "ticket_id": ticket_id, "decision": decision},
            headers={"Authorization": f"Bearer {token}"}
        )
        print(f"[{label}] 状态码: {resp.status_code}, 响应: {resp.text[:200]}")

async def main():
    # 同一个 ticket_id，同时发两个请求
    
    token = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJhZG1pbiIsInJvbGUiOiJhZG1pbiIsImV4cCI6MTc5NzMyNTIxOX0.S3OPVtSCvV6qejUZ4k3xTA6J4d2vHY_4h5QxGG1zwcs'
    ticket_id = 45
    thread_id = 'ee1473a8-6a37-4999-8e27-a5a1b4ec44d9'

    await asyncio.gather(
        approve(ticket_id, thread_id, token, "请求A", "REJECTED"),
        approve(ticket_id, thread_id, token, "请求B","APPROVED"),
    )

asyncio.run(main())