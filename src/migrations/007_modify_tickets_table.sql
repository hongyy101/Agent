ALTER TABLE approval_tickets ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ;
ALTER TABLE approval_tickets ADD COLUMN IF NOT EXISTS timeout_reason VARCHAR(255);

UPDATE approval_tickets SET expires_at = created_at + INTERVAL '5 minutes'
WHERE status = 'PENDING' AND expires_at IS NULL;

UPDATE approval_tickets SET expires_at = created_at
WHERE expires_at IS NULL;
