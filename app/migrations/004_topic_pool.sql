-- 004: topic pool — good candidates from one topic request are kept so later videos can use them without an API call

CREATE TABLE topic_pool (
    id          BIGSERIAL PRIMARY KEY,
    channel_id    BIGINT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    data        JSONB NOT NULL,
    score        REAL NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    used_at  TIMESTAMPTZ
);
CREATE INDEX topic_pool_channel ON topic_pool (channel_id, used_at);
