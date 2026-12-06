# CoworkApp 封装，挂载你的 LangGraph  -> 将来可能会使用coworkapp的UI组件，暂时使用streamlit
import streamlit as st
import httpx
import json

st.set_page_config(page_title="Agent 控制台", page_icon="🤖", layout="wide")
st.title("🤖 企业级 AI Agent 控制台")

# 侧边栏：配置 Token 和后端地址
with st.sidebar:
    st.header("⚙️ 设置")
    api_url = st.text_input("API 地址", value="http://127.0.0.1:8080")
    jwt_token = st.text_area("JWT Token", placeholder="粘贴你的 user 或 guest Token")
    st.info("提示：可以用 Postman 调 /create_token 接口生成 Token。")

# 初始化聊天记录
if "messages" not in st.session_state:
    st.session_state.messages = []

# 渲染历史消息
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])

# 用户输入
if prompt := st.chat_input("请输入你的问题..."):
    # 1. 显示用户消息
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # 2. 显示 AI 回复（流式）
    with st.chat_message("assistant"):
        response_placeholder = st.empty()
        full_response = ""
        
        # 准备请求头
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {jwt_token}" if jwt_token else ""
        }
        
        # 使用 httpx 的流式请求
        try:
            with httpx.stream("POST", f"{api_url}/chat_stream", json={"message": prompt}, headers=headers, timeout=60.0) as response:
                if response.status_code != 200:
                    st.error(f"请求失败: {response.read().decode('utf-8')}")
                else:
                    for line in response.iter_lines():
                        if line.startswith("data: "):
                            data_str = line[6:] # 去掉 "data: "
                            if data_str == "[DONE]":
                                break
                            try:
                                data = json.loads(data_str)
                                if data.get("type") == "text":
                                    full_response += data.get("content", "")
                                    response_placeholder.markdown(full_response + "▌")
                                elif data.get("type") == "tool_start":
                                    st.info(f"🛠️ 正在调用工具: {data.get('tool')}")
                            except json.JSONDecodeError:
                                pass
                    
                    # 流结束，渲染最终文本
                    response_placeholder.markdown(full_response)
                    st.session_state.messages.append({"role": "assistant", "content": full_response})
        except Exception as e:
            st.error(f"连接失败: {e}")