import streamlit as st
import httpx
import json

st.set_page_config(page_title="Agent 控制台", page_icon="🤖", layout="wide")
st.title("🤖 企业级 AI Agent 控制台")

with st.sidebar:
    st.header("⚙️ 设置")
    api_url = st.text_input("API 地址", value="http://127.0.0.1:8080")
    jwt_token = st.text_area("JWT Token", placeholder="粘贴你的 user 或 guest Token")
    st.info("提示：可以用 Postman 调 /create_token 接口生成 Token。")

# 清理 Token 前后的空格（防止 Bearer 双写问题）
clean_token = jwt_token.replace("Bearer ", "").strip() if jwt_token else ""

# 初始化 session_state
if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_approval" not in st.session_state:
    st.session_state.pending_approval = None
if "thread_id" not in st.session_state:
    st.session_state.thread_id = None

# 渲染历史消息
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# ========== 审批卡片渲染逻辑 ==========
if st.session_state.pending_approval:
    
    info = st.session_state.pending_approval
    st.error(f"🚨 **需要人工审批**: 检测到高风险操作 `{info.get('tool_name')}`")
    st.json(info.get("tool_args"))
    
    col1, col2 = st.columns(2)
    
    # 批准按钮
    with col1:
        if st.button("✅ 批准执行", use_container_width=True, type="primary"):
            with st.spinner("正在恢复执行..."):
                try:
                    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {clean_token}"}
                    resp = httpx.post(
                        f"{api_url}/approval",
                        json={"thread_id": st.session_state.thread_id, "decision": "approved"},
                        headers=headers, timeout=60.0
                    )
                    data = resp.json()
                    reply = data.get("reply", "")
                    st.session_state.messages.append({"role": "assistant", "content": f"✅ 已批准执行。\n\n{reply}"})
                    st.session_state.pending_approval = None
                    st.rerun()
                except Exception as e:
                    st.error(f"审批请求失败: {e}")
                    
    # 拒绝按钮
    with col2:
        if st.button("❌ 拒绝执行", use_container_width=True):
            with st.spinner("正在取消..."):
                try:
                    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {clean_token}"}
                    resp = httpx.post(
                        f"{api_url}/approval",
                        json={"thread_id": st.session_state.thread_id, "decision": "rejected"},
                        headers=headers, timeout=60.0
                    )
                    data = resp.json()
                    reply = data.get("reply", "")
                    st.session_state.messages.append({"role": "assistant", "content": f"🚫 已拒绝执行。\n\n{reply}"})
                    st.session_state.pending_approval = None
                    st.rerun()
                except Exception as e:
                    st.error(f"取消请求失败: {e}")

# ========== 聊天输入与流式请求 ==========
if prompt := st.chat_input("请输入你的问题..."):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        response_placeholder = st.empty()
        full_response = ""
        
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {clean_token}" if clean_token else ""
        }
        
        try:
            # 注意：这里用 /chat 接口，因为要支持中断状态（非流式）
            # 如果你坚持用流式，需要在 SSE 里处理 interrupt 事件，这会复杂很多。
            # 为了演示 HITL，这里先用阻塞式 /chat。
            with st.spinner("Agent 正在思考..."):

                payload = {"message": prompt}
                if st.session_state.thread_id:
                    payload["thread_id"] = st.session_state.thread_id

                resp = httpx.post(
                    f"{api_url}/chat", 
                    json=payload, 
                    headers=headers, 
                    timeout=60.0
                )
                
                if resp.status_code != 200:
                    st.error(f"请求失败: {resp.text}")
                else:
                    data = resp.json()
                    if data.get("status") == "interrupted":
                        # 挂起！保存审批信息
                        st.session_state.pending_approval = data.get("interrupt_info")
                        st.session_state.thread_id = data.get("thread_id")
                        st.warning("⚠️ 检测到敏感操作，请在上方审批卡片中处理。")
                        st.rerun()
                    else:
                        # 正常完成
                        reply = data.get("reply", "")
                        response_placeholder.markdown(reply)
                        st.session_state.messages.append({"role": "assistant", "content": reply})
                        
        except Exception as e:
            st.error(f"连接失败: {e}")