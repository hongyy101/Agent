import asyncio
import httpx

async def send_request(role: str, token: str, message: str):
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.post(
            "http://127.0.0.1:8080/chat",
            headers= {"Authorization": f"Bearer {token}"},
            json={"message": message}
            )
        print(f"[{role}] 结果: {resp.json()['reply'][:50]}...")

async def main():
    user_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyXzAwMSIsInJvbGUiOiJ1c2VyIiwiZXhwIjoxNzk2MTgxMTY3fQ.Nlr8BtBSVZ0L1Fryquy-KiKAygh5x4zgSogjBShsd34"
    guest_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyXzAwMSIsInJvbGUiOiJndWVzdCIsImV4cCI6MTc5NjE4MTE4M30.gm8ZItzUeVgsY4-ZsJXZOZ4p2Ff4ODxpUU5N0p7Jyrc"

    await asyncio.gather(
        send_request("user", user_token, "今天北京天气怎么样"),
        send_request("guest", guest_token, "今天北京天气怎么样"),
        send_request("user", user_token, "今天天津天气怎么样")
    )

if __name__ == "__main__":
    asyncio.run(main())