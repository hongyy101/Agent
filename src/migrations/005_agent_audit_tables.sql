CREATE TABLE IF NOT EXISTS agent_audit_log (
    id SERIAL PRIMARY KEY,
    thread_id VARCHAR(255) NOT NULL,
    operator VARCHAR(100) NOT NULL,       -- 操作人（当前用 user_id）
    role VARCHAR(50) NOT NULL,            -- 操作人角色（user/admin）
    tool_name VARCHAR(100) NOT NULL,      -- 被审批的工具
    tool_call_id VARCHAR(255) NOT NULL,   -- 具体的工具调用ID
    decision VARCHAR(50) NOT NULL,        -- APPROVED / REJECTED
    tool_args JSONB,                      -- 工具的入参（比如用户ID）
    created_at TIMESTAMPTZ DEFAULT NOW()  -- 审批时间戳
);

-- 给常用查询字段加索引
CREATE INDEX IF NOT EXISTS idx_audit_thread_id ON agent_audit_log (thread_id);
CREATE INDEX IF NOT EXISTS idx_audit_created_at ON agent_audit_log (created_at);


ALTER TABLE agent_audit_log ADD COLUMN IF NOT EXISTS latency_ms INTEGER;
ALTER TABLE agent_audit_log ADD COLUMN IF NOT EXISTS trace_id VARCHAR(255);