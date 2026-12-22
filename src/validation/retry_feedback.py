# 验证失败后注入反馈
from langchain_core.messages import SystemMessage

def build_retry_feedback(feedback: str) -> SystemMessage:
    return SystemMessage(
        content=f"上一轮回复未通过字段验证：{feedback}。请严格依据 ToolMessage 中的字段值重新回答，不要编造或修改订单号、状态、金额。"
    )