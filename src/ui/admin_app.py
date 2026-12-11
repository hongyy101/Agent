import streamlit as st
import httpx
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="管理员审批台", page_icon="🛡️", layout="centered")
st.title("🛡️ 企业级 Agent 审批中心")

with st.sidebar:
    st.header("⚙️ 设置")
    api_url = st.text_input("API 地址", value="http://127.0.0.1:8080")
    jwt_token = st.text_area("管理员 JWT Token")
    clean_token = jwt_token.replace("Bearer ", "").strip() if jwt_token else ""

# 自动刷新页面（拉取新工单）
st_autorefresh(interval=5000, key="admin_refresh")

st.subheader("📬 待处理工单")
headers = {"Authorization": f"Bearer {clean_token}"}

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
                        res = httpx.post(f"{api_url}/tickets/{t['id']}/approve", json={"thread_id": t['thread_id'], "decision": "APPROVED"}, headers=headers)
                        if res.status_code == 200:
                            st.success("已批准并恢复 Agent 执行！")
                            st.rerun()
                        else:
                            st.error(f"操作失败: {res.text}")
                with col2:
                    if st.button("❌ 拒绝", key=f"reject_{t['id']}", use_container_width=True):
                        res = httpx.post(f"{api_url}/tickets/{t['id']}/approve", json={"thread_id": t['thread_id'], "decision": "REJECTED"}, headers=headers)
                        if res.status_code == 200:
                            st.warning("已拒绝该操作。")
                            st.rerun()
                        else:
                            st.error(f"操作失败: {res.text}")
    else:
        st.error("获取工单失败，请检查 Token")
except Exception as e:
    st.error(f"连接失败: {e}")