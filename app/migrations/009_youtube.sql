-- 009: automatic YouTube upload (stage 3), per-channel auto-approval and publishing settings

ALTER TABLE channels ADD COLUMN auto_approval INTEGER NOT NULL DEFAULT 0;
ALTER TABLE channels ADD COLUMN yt_category TEXT NOT NULL DEFAULT '27';
ALTER TABLE channels ADD COLUMN synthetic_disclosure INTEGER NOT NULL DEFAULT 0;

ALTER TABLE videos ADD COLUMN youtube_id TEXT;
ALTER TABLE videos ADD COLUMN upload_status TEXT NOT NULL DEFAULT '';
ALTER TABLE videos ADD COLUMN upload_error TEXT;
ALTER TABLE videos ADD COLUMN upload_attempt INTEGER NOT NULL DEFAULT 0;
ALTER TABLE videos ADD COLUMN next_upload TIMESTAMPTZ;
ALTER TABLE videos ADD COLUMN upload TIMESTAMPTZ;

CREATE INDEX videos_upload_idx ON videos (status, upload_status);
