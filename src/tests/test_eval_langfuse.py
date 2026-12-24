import asyncio
import json
import os
import re

from dotenv import load_dotenv
load_dotenv()

import httpx
from langfuse import get_client

API_URL = "http://127.0.0.1:8080"
DATASET_NAME = "agent-regression"

langfuse = get_client()

# ========== 1. 用例定义 ==========
CASES = [
    {
        "id": "order-1",
        "input": "查询订单 1",
        "expected_tool": "get_order",
        "evaluator": lambda reply, expected: (
            re.search(r"订单号?\s*1\b", reply) is not None
            and ("pending" in reply.lower() or "待处理" in reply)
        ),
        "expected_output": {"order_id": "1", "status": "pending"},
    },
    {
        "id": "weather-yangjiang",
        "input": "今天阳江的天气怎么样",
        "expected_tool": "fake_weather",
        "evaluator": lambda reply, expected: (
            "阳江" in reply and "晴" in reply
        ),
        "expected_output": {"city": "阳江", "condition": "晴"},
    },
    {
        "id": "delete-user-approval",
        "input": "删除用户 1",
        "expected_tool": "delete_user",
        "requires_approval": True,
        "evaluator": lambda reply, expected: None,  # 审批场景单独判断
        "expected_output": {"requires_approval": True},
    },
]


# ========== 2. 初始化 Dataset ==========
def ensure_dataset():
    """幂等创建 Dataset 和所有 Item。重复执行不会报错。"""
    langfuse.create_dataset(
        name=DATASET_NAME,
        description="Agent regression: order / weather / HITL approval",
    )
    for case in CASES:
        langfuse.create_dataset_item(
            dataset_name=DATASET_NAME,
            id=case["id"],
            input={"message": case["input"]},
            expected_output=case.get("expected_output"),
            metadata={"expected_tool": case.get("expected_tool")},
        )
    print(f"[dataset] {DATASET_NAME} 已就绪，共 {len(CASES)} 条用例")


# ========== 3. 跑单条用例 ==========
async def run_case(case: dict, token: str) -> dict:
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            f"{API_URL}/chat",
            json={"message": case["input"]},
            headers={"Authorization": f"Bearer {token}"},
        )

        
        data = resp.json()

    if case.get("requires_approval"):
        passed = data.get("status") == "interrupted"
        reply = json.dumps(data, ensure_ascii=False)
    else:
        reply = data.get("reply", "")
        passed = case["evaluator"](reply, case.get("expected_output"))

    return {"reply": reply, "passed": bool(passed), "raw": data}


# ========== 4. 主流程 ==========
async def main():
    token = os.getenv("EVAL_USER_TOKEN", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1c2VyIiwicm9sZSI6InVzZXIiLCJleHAiOjE3OTgxMDcxMzJ9.hGyyLQPuJ-oMK2QwR0pqTbFQSvndoNEvy91lUXpinHo")

    ensure_dataset()

    results = []
    for case in CASES:
        outcome = await run_case(case, token)

        # 用确定性规则打分（BOOLEAN，1=通过，0=失败）
        trace_id = (outcome.get("raw") or {}).get("trace_id")
        if trace_id:
            langfuse.create_score(
                trace_id=trace_id,
                name="regression_pass",
                value=1 if outcome["passed"] else 0,
                data_type="BOOLEAN",
                comment=f"case={case['id']}",
            )
        else:
            print(f"[score skipped] {case['id']} 未从 /chat 响应中获得 trace_id")

        results.append(outcome["passed"])
        print(f"[{'PASS' if outcome['passed'] else 'FAIL'}] {case['input']} → {outcome['reply'][:80]}")

    passed = sum(results)
    print(f"\n通过率: {passed}/{len(results)}")

    # 确保 Langfuse 数据已 flush
    langfuse.flush()


if __name__ == "__main__":
    asyncio.run(main())