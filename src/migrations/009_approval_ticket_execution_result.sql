ALTER TABLE approval_tickets
ADD COLUMN IF NOT EXISTS execution_result JSONB;
