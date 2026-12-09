-- 008: stock images used (so the same photo doesn't keep showing up on the same channel)

CREATE TABLE media_usage (
    id         BIGSERIAL PRIMARY KEY,
    channel_id   BIGINT REFERENCES channels(id) ON DELETE CASCADE,
    video_id   BIGINT,
    source     TEXT NOT NULL,
    media_id   TEXT NOT NULL,
    time      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX media_usage_channel ON media_usage (channel_id, source, media_id);
