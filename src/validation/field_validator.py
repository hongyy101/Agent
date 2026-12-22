# 字段级比对（订单号/状态/金额）
class BaseFieldValidator:
    def validate(self, reply: str, tool_data: dict) -> str | None:
        return None

class PassThroughValidator(BaseFieldValidator):
    def validate(self, reply: str, tool_data: dict) -> str | None:
        return None

class OrderFieldValidator(BaseFieldValidator):

    STATUS_WORDS = {
        "shipped": ["已发货", "发货"],
        "delivered": ["已送达", "已签收"],
        "pending": ["待处理", "待发货"],
        "cancelled": ["已取消", "取消"],
    }

    def validate(self, reply: str, tool_data: dict) -> str | None:
        feedback = []
        order_id = tool_data.get("order_id", "")
        if order_id and str(order_id) not in reply:
            feedback.append("工具返回的订单号是 {order_id}，但回复中没有提到。")

        status = tool_data.get("status","")
        if status and status in self.STATUS_WORDS:
            if not any(w in reply for w in self.STATUS_WORDS[status]):
                feedback.append(f"工具返回的订单状态是 {status}（{self.STATUS_WORDS[status]}），回复中没有一致的状态描述。")

        amount = tool_data.get("amount")
        if amount is not None:
            amount_str = f"{amount:.2f}" if isinstance(amount, (int, float)) else str(amount)
            if amount_str not in reply and str(amount) not in reply:
                feedback.append(f"工具返回的金额是 {amount_str}，回复中没有提到该金额。")

        return "；".join(feedback) if feedback else None
        
class Validators:
    tool_validator_map = {
        "get_order": OrderFieldValidator(),
        "cancel_order": OrderFieldValidator(),
        "update_order": OrderFieldValidator(),
        "fake_weather": PassThroughValidator(),
        "fake_weather_http": PassThroughValidator(),
        "get_user_info": PassThroughValidator(),
        "delete_user": PassThroughValidator(),
        "fake_search": PassThroughValidator(),
        "search_docs": PassThroughValidator(),
    }