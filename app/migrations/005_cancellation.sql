-- 005: cancellation during production. New status 'cancel' + a cancel-request flag the worker checks at every step.

ALTER TABLE videos ADD COLUMN cancel_requested INTEGER NOT NULL DEFAULT 0;

-- @postgres
ALTER TABLE videos DROP CONSTRAINT IF EXISTS videos_status_check;
ALTER TABLE videos ADD CONSTRAINT videos_status_check CHECK (status IN ('queued', 'generating', 'approval_pending',
    'approved', 'rejected', 'error', 'published', 'cancel'));
-- @end

-- @sqlite
PRAGMA writable_schema = ON;
UPDATE sqlite_master SET sql = replace(sql, '''rejected'', ''error'', ''published'')', '''rejected'', ''error'', ''published'', ''cancel'')')
    WHERE type = 'table' AND name = 'videos';
PRAGMA writable_schema = OFF;
-- @end
