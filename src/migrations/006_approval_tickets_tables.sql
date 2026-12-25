# 审批表
CREATE TABLE IF NOT EXISTS approval_tickets (
    id SERIAL PRIMARY KEY,
    thread_id VARCHAR(255) NOT NULL,
    tool_name VARCHAR(100) NOT NULL,
    tool_call_id VARCHAR(255) NOT NULL,
    tool_args JSONB,
    requester VARCHAR(100) NOT NULL,     -- 发起人（比如 user_001）
    status VARCHAR(50) NOT NULL DEFAULT 'PENDING', -- PENDING / APPROVED / REJECTED / TIMEOUT
    trace_id VARCHAR(255),
    execution_result JSONB,
    timeout_reason VARCHAR(255),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),
    expires_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_ticket_status ON approval_tickets (status);