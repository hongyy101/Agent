import streamlit as st
import httpx
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="管理员审批台", page_icon="🛡️", layout="wide")
st.title("🛡️ 企业级 Agent 审批中心")

with st.sidebar:
    st.header("⚙️ 设置")
    api_url = st.text_input("API 地址", value="http://127.0.0.1:8080")
    jwt_token = st.text_area("管理员 JWT Token")
    clean_token = jwt_token.replace("Bearer ", "").strip() if jwt_token else ""

# 自动刷新（拉取新工单 + 刷新审计）
st_autorefresh(interval=5000, key="admin_refresh")

headers = {"Authorization": f"Bearer {clean_token}"}

approval_notice = st.session_state.pop("approval_notice", None)
if approval_notice:
    notice_type, notice_message = approval_notice
    if notice_type == "error":
        st.error(notice_message)
    elif notice_type == "warning":
        st.warning(notice_message)
    else:
        st.success(notice_message)

tab_tickets, tab_audit = st.tabs(["📬 待处理工单", "📋 审计日志"])

# ================= 1. 待处理工单 =================
with tab_tickets:
    st.subheader("📬 待处理工单")
    try:
        resp = httpx.get(f"{api_url}/tickets/pending", headers=headers)
        if resp.status_code == 200:
            tickets = resp.json()
            if not tickets:
                st.info("暂无待办工单，喝杯咖啡吧 ☕")
            for t in tickets:
                with st.expander(f"工单 #{t['id']} | 操作：{t['tool_name']}", expanded=True):
                    st.write(f"**发起人**：{t['requester']}")
                    st.write(f"**参数**：")
                    st.json(t['tool_args'])

                    col1, col2 = st.columns(2)
                    with col1:
                        if st.button("✅ 批准", key=f"approve_{t['id']}", use_container_width=True, type="primary"):
                            res = httpx.post(
                                f"{api_url}/tickets/{t['id']}/approve",
                                json={"thread_id": t['thread_id'], "decision": "APPROVED"},
                                headers=headers,
                            )
                            if res.status_code == 200:
                                data = res.json()
                                if data.get("status") == "execution_failed":
                                    error = data.get("error") or {}
                                    message = error.get("message", "工具执行失败")
                                    st.session_state.approval_notice = (
                                        "error",
                                        f"工单 #{t['id']} 已批准，但工具执行失败：{message}",
                                    )
                                elif data.get("execution_status") == "failed":
                                    error = data.get("error") or {}
                                    message = error.get("message", "工具执行失败")
                                    st.session_state.approval_notice = (
                                        "error",
                                        f"工单 #{t['id']} 已批准，但工具执行失败：{message}；另有新工单待审批。",
                                    )
                                else:
                                    st.session_state.approval_notice = (
                                        "success",
                                        f"工单 #{t['id']} 已批准并执行完成。",
                                    )
                                st.rerun()
                            else:
                                st.error(f"操作失败: {res.text}")
                    with col2:
                        if st.button("❌ 拒绝", key=f"reject_{t['id']}", use_container_width=True):
                            res = httpx.post(
                                f"{api_url}/tickets/{t['id']}/approve",
                                json={"thread_id": t['thread_id'], "decision": "REJECTED"},
                                headers=headers,
                            )
                            if res.status_code == 200:
                                st.session_state.approval_notice = (
                                    "warning",
                                    f"工单 #{t['id']} 已拒绝，操作未执行。",
                                )
                                st.rerun()
                            else:
                                st.error(f"操作失败: {res.text}")
        else:
            st.error("获取工单失败，请检查 Token")
    except Exception as e:
        st.error(f"连接失败: {e}")

# ================= 2. 审计日志 =================
with tab_audit:
    st.subheader("📋 审计日志筛选")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        f_tool = st.text_input("工具名", placeholder="delete_user")
    with col2:
        f_decision = st.selectbox("审批结果", ["全部", "APPROVED", "REJECTED"])
    with col3:
        f_operator = st.text_input("操作人", placeholder="admin")
    with col4:
        f_thread = st.text_input("thread_id")

    params = {"limit": 20}
    if f_tool:
        params["tool_name"] = f_tool
    if f_decision != "全部":
        params["decision"] = f_decision
    if f_operator:
        params["operator"] = f_operator
    if f_thread:
        params["thread_id"] = f_thread

    try:
        resp = httpx.get(f"{api_url}/audit_logs", params=params, headers=headers, timeout=5.0)
        if resp.status_code == 200:
            logs = resp.json()
            if not logs:
                st.info("暂无审计日志")
            else:
                for log in logs:
                    trace_id = log.get("trace_id") or "-"
                    latency = log.get("latency_ms")
                    latency_str = f"{latency} ms" if latency is not None else "-"
                    icon = "✅" if log["decision"] == "APPROVED" else "🚫"
                    st.markdown(
                        f"{icon} **{log['created_at'][11:19]}** | 操作人 `{log['operator']}` | "
                        f"工具 `{log['tool_name']}` | 延迟 `{latency_str}` | trace `{trace_id[:12]}...`"
                    )
                    st.caption(f"thread_id: {log['thread_id']} | args: {log['tool_args']}")
        else:
            st.error(f"查询失败: {resp.text}")
    except Exception as e:
        st.error(f"连接失败: {e}")