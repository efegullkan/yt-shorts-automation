-- 002: AI and voiceover fields, API call/cost log

ALTER TABLE videos ADD COLUMN stage TEXT NOT NULL DEFAULT '';
ALTER TABLE videos ADD COLUMN topic TEXT NOT NULL DEFAULT '';
ALTER TABLE videos ADD COLUMN cost_usd REAL NOT NULL DEFAULT 0;
ALTER TABLE videos ADD COLUMN ai_notes JSONB;

ALTER TABLE channels ADD COLUMN voice_id TEXT NOT NULL DEFAULT '';
ALTER TABLE channels ADD COLUMN voice_speed REAL NOT NULL DEFAULT 1.0;
ALTER TABLE channels ADD COLUMN target_duration INTEGER NOT NULL DEFAULT 40;
ALTER TABLE channels ADD COLUMN backdrop TEXT NOT NULL DEFAULT 'space';
ALTER TABLE channels ADD COLUMN web_search INTEGER NOT NULL DEFAULT 1;

CREATE TABLE api_calls (
    id              BIGSERIAL PRIMARY KEY,
    video_id        BIGINT REFERENCES videos(id) ON DELETE SET NULL,
    channel_id        BIGINT REFERENCES channels(id) ON DELETE SET NULL,
    provider       TEXT NOT NULL,
    step            TEXT NOT NULL,
    model           TEXT NOT NULL DEFAULT '',
    input           INTEGER NOT NULL DEFAULT 0,
    output           INTEGER NOT NULL DEFAULT 0,
    cache_write  INTEGER NOT NULL DEFAULT 0,
    cache_reading  INTEGER NOT NULL DEFAULT 0,
    search           INTEGER NOT NULL DEFAULT 0,
    chars        INTEGER NOT NULL DEFAULT 0,
    cost_usd     REAL NOT NULL DEFAULT 0,
    duration_sec         REAL,
    success        INTEGER NOT NULL DEFAULT 1,
    error            TEXT,
    time           TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX api_calls_video_idx ON api_calls (video_id);
CREATE INDEX api_calls_time_idx ON api_calls (time);
