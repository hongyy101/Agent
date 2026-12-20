import streamlit as st
import httpx
from streamlit_autorefresh import st_autorefresh

st.set_page_config(page_title="Agent 控制台", page_icon="🤖", layout="wide")
st.title("🤖 企业级 AI Agent 控制台")

# ================= 1. 初始化 Session State =================
if "messages" not in st.session_state:
    st.session_state.messages = []
if "pending_approval" not in st.session_state:
    st.session_state.pending_approval = None
if "thread_id" not in st.session_state:
    st.session_state.thread_id = None
if "ticket_id" not in st.session_state:
    st.session_state.ticket_id = None  # 👈 新增：记录当前工单号
if "polling_active" not in st.session_state:
    st.session_state.polling_active = False  # 👈 新增：控制是否开启轮询

# ================= 2. 侧边栏（带局部自动刷新） =================
@st.fragment(run_every=5)
def render_audit_logs(api_url, clean_token):
    st.subheader("📋 审批审计日志 (实时)")
    try:
        headers = {"Authorization": f"Bearer {clean_token}"}
        resp = httpx.get(f"{api_url}/audit_logs?limit=5", headers=headers, timeout=5.0)
        if resp.status_code == 200:
            logs = resp.json()
            if logs:
                for log in logs:
                    time_str = log["created_at"][11:19]
                    icon = "✅" if log["decision"] == "APPROVED" else "🚫"
                    st.caption(f"{icon} `{time_str}` | {log['operator']} 操作了 `{log['tool_name']}`")
            else:
                st.info("暂无审批记录")
        else:
            st.warning("获取审计日志失败")
    except Exception as e:
        st.error(f"连接失败: {e}")

with st.sidebar:
    st.header("⚙️ 设置")
    api_url = st.text_input("API 地址", value="http://127.0.0.1:8080")
    jwt_token = st.text_area("JWT Token", placeholder="粘贴你的 user 或 guest Token")
    
    if st.button("🧹 清空当前对话", use_container_width=True):
        st.session_state.messages = []
        st.session_state.pending_approval = None
        st.session_state.thread_id = None
        st.session_state.ticket_id = None
        st.session_state.polling_active = False
        st.rerun()

    clean_token = jwt_token.replace("Bearer ", "").strip() if jwt_token else ""
    st.markdown("---")
    
    render_audit_logs(api_url, clean_token)

# ================= 3. 轮询后台管理员审批状态 =================
if st.session_state.polling_active and st.session_state.ticket_id:
    st_autorefresh(interval=3000, key="polling_ticket_refresh")
    
    try:
        headers = {"Authorization": f"Bearer {clean_token}"}
        resp = httpx.get(f"{api_url}/ticket-status/{st.session_state.ticket_id}", headers=headers)
        if resp.status_code == 200:
            data = resp.json()
            status = data.get("status")
            
            if status in ["COMPLETED", "EXECUTION_FAILED", "APPROVED", "REJECTED", "TIMEOUT"]:
                result = data.get("execution_result") or {}
                next_ticket_id = result.get("next_ticket_id")

                if status in ["COMPLETED", "APPROVED"]:
                    icon = "✅" 
                    reply = result.get("reply", "")
                    msg = "管理员已批准并执行完毕。"
                    if reply:
                        msg = f"{msg}\n\n{reply}"
                elif status == "EXECUTION_FAILED":
                    icon = "❌"
                    error = data.get("execution_result") or {}
                    error_message = error.get("message", "工具执行失败")
                    msg = f"管理员已批准，但工具执行失败：{error_message}"
                elif status == "REJECTED":
                    icon = "🚫"
                    msg = "管理员已拒绝该操作。"
                elif status == "TIMEOUT":
                    icon = "⏳"
                    msg = "管理员长时间未处理，当前操作已超时自动拒绝。"

                if next_ticket_id:
                    content = f"{icon} 当前审批结果：{msg}\n\n还有下一项操作，继续等待管理员审批..."
                    st.session_state.ticket_id = next_ticket_id
                    st.session_state.polling_active = True
                else:
                    content = f"{icon} 审批流程结束：{msg}"
                    st.session_state.ticket_id = None
                    st.session_state.polling_active = False

                st.session_state.messages.append({"role": "assistant", "content": content})
                st.rerun()
    except Exception as e:
        print(f"{e}")

# ================= 4. 渲染历史消息 =================
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# ================= 5. 审批卡片逻辑（仅 Admin 环内审批触发） =================
if st.session_state.pending_approval:
    info = st.session_state.pending_approval
    st.error(f"🚨 **需要人工审批**: 检测到高风险操作 `{info.get('tool_name')}`")
    st.json(info.get("tool_args"))
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("✅ 批准执行", use_container_width=True, type="primary"):
            with st.spinner("正在恢复执行..."):
                headers = {"Content-Type": "application/json", "Authorization": f"Bearer {clean_token}"}
                try:
                    resp = httpx.post(
                        f"{api_url}/approval",
                        json={"thread_id": st.session_state.thread_id, "ticket_id": st.session_state.ticket_id, "decision": "APPROVED"},
                        headers=headers, timeout=60.0
                    )
                    
                    if resp.status_code != 200:
                        st.error(f"请求失败: {resp.text}")
                    else:
                        data = resp.json()
                        if data.get("status") == "interrupted":
                            st.session_state.pending_approval = data.get("interrupt_info")
                            st.session_state.ticket_id = data.get("ticket_id")
                            if data.get("execution_status") == "failed":
                                error = data.get("error") or {}
                                error_message = error.get("message", "工具执行失败")
                                content = f"❌ 已批准当前操作，但工具执行失败：{error_message}\n\n还有一个操作待审批..."
                            else:
                                content = "✅ 已批准当前操作。还有一个操作待审批..."
                            st.session_state.messages.append({"role": "assistant", "content": content})
                        elif data.get("status") == "execution_failed":
                            error = data.get("error") or {}
                            error_message = error.get("message", "工具执行失败")
                            st.session_state.messages.append({
                                "role": "assistant",
                                "content": f"❌ 已批准，但工具执行失败：{error_message}",
                            })
                            st.session_state.pending_approval = None
                            st.session_state.ticket_id = None
                        else:
                            reply = data.get("reply", "")
                            st.session_state.messages.append({"role": "assistant", "content": f"✅ 已批准执行。\n\n{reply}"})
                            st.session_state.pending_approval = None
                            st.session_state.ticket_id = None
                        
                        st.rerun()
                except Exception as e:
                    st.error(f"审批请求异常: {e}")
                    
    with col2:
        if st.button("❌ 拒绝执行", use_container_width=True):
            with st.spinner("正在取消..."):
                headers = {"Content-Type": "application/json", "Authorization": f"Bearer {clean_token}"}
                try:
                    resp = httpx.post(
                        f"{api_url}/approval",
                        json={"thread_id": st.session_state.thread_id, "ticket_id": st.session_state.ticket_id, "decision": "REJECTED"},
                        headers=headers, timeout=60.0
                    )
                    
                    if resp.status_code != 200:
                        st.error(f"请求失败: {resp.text}")
                    else:
                        data = resp.json()
                        if data.get("status") == "interrupted":
                            st.session_state.pending_approval = data.get("interrupt_info")
                            st.session_state.ticket_id = data.get("ticket_id")
                            st.session_state.messages.append({"role": "assistant", "content": "🚫 已拒绝当前操作。还有一个操作待审批..."})
                        else:
                            reply = data.get("reply", "")
                            st.session_state.messages.append({"role": "assistant", "content": f"🚫 已拒绝执行。\n\n{reply}"})
                            st.session_state.pending_approval = None
                            st.session_state.ticket_id = None
                        
                        st.rerun()
                except Exception as e:
                    st.error(f"取消请求异常: {e}")

# ================= 6. 聊天输入区 =================
# 如果有待审批 或 正在等待轮询，则禁用输入
input_disabled = (clean_token == "") or (st.session_state.pending_approval is not None) or st.session_state.polling_active

if st.session_state.polling_active:
    placeholder_text = "等待管理员审批中，请稍候..."
elif st.session_state.pending_approval:
    placeholder_text = "请先处理上方的审批请求..."
else:
    placeholder_text = "请输入你的问题..."

if prompt := st.chat_input(placeholder_text, disabled=input_disabled):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Agent 正在思考..."):
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {clean_token}"
            }
            payload = {"message": prompt}
            if st.session_state.thread_id:
                payload["thread_id"] = st.session_state.thread_id

            try:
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
                    
                    # === 核心双轨制判断逻辑 ===
                    if data.get("status") == "interrupted":
                        st.session_state.thread_id = data.get("thread_id")
                        st.session_state.ticket_id = data.get("ticket_id") # 👈 同步保存 ticket_id
                        current_role = data.get("role")
                        
                        if current_role == "admin":
                            # Admin 模式：环内审批
                            st.session_state.pending_approval = data.get("interrupt_info")
                            st.session_state.polling_active = False
                            st.warning("⚠️ 检测到敏感操作，请直接审批（管理员模式）。")
                            st.session_state.messages.append({"role": "assistant", "content": "⚠️ 等待您的直接审批。"})
                        else:
                            # User 模式：带外审批
                            st.session_state.pending_approval = None 
                            st.session_state.polling_active = True # 👈 开启轮询！
                            st.info("📩 审批工单已提交，请等待管理员在后台处理...")
                            st.session_state.messages.append({"role": "assistant", "content": "📩 已提交审批工单，等待管理员处理。"})
                        
                        st.rerun()
                        
                    else:
                        # 正常完成
                        reply = data.get("reply", "")
                        st.markdown(reply)
                        st.session_state.messages.append({"role": "assistant", "content": reply})
                        
            except Exception as e:
                st.error(f"连接后端失败: {e}")
