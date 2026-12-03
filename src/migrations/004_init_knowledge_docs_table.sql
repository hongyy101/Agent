-- 1. 确保 pgvector 扩展启用
CREATE EXTENSION IF NOT EXISTS vector;

-- 2. 创建向量知识库表
CREATE TABLE IF NOT EXISTS knowledge_docs (
    langchain_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    content TEXT NOT NULL,
    embedding VECTOR(1024) NOT NULL,
    langchain_metadata JSONB
);

-- 3. 在 metadata 字段上建 GIN 索引（支持按部门、密级等高频 JSON 查询）
CREATE INDEX IF NOT EXISTS idx_knowledge_metadata ON knowledge_docs USING GIN (langchain_metadata);