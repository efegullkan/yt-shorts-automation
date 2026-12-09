-- 001: channels, videos and the video event history

CREATE TABLE channels (
    id              BIGSERIAL PRIMARY KEY,
    name              TEXT NOT NULL UNIQUE,
    lang             TEXT NOT NULL CHECK (lang IN ('tr', 'en', 'de')),
    content_kind     TEXT NOT NULL CHECK (content_kind IN ('script', 'clip', 'comedy')),
    niche             TEXT NOT NULL DEFAULT '',
    style_guide    TEXT NOT NULL DEFAULT '',
    brand_name       TEXT NOT NULL DEFAULT '',
    accent_color      TEXT NOT NULL DEFAULT '#ffd24a',
    source_note     TEXT NOT NULL DEFAULT '',
    publish_hours  JSONB NOT NULL DEFAULT '["18:00"]',
    daily_video    INTEGER NOT NULL DEFAULT 1 CHECK (daily_video BETWEEN 0 AND 20),
    status           TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'test')),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE videos (
    id               BIGSERIAL PRIMARY KEY,
    channel_id         BIGINT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    status            TEXT NOT NULL DEFAULT 'queued'
                     CHECK (status IN ('queued', 'generating', 'approval_pending', 'approved',
                                      'rejected', 'error', 'published')),
    title           TEXT NOT NULL DEFAULT '',
    description         TEXT NOT NULL DEFAULT '',
    plan             JSONB NOT NULL,
    file            TEXT,
    duration_sec          REAL,
    render_sec        REAL,
    error             TEXT,
    reject_reason       TEXT,
    reject_note         TEXT,
    source_video_id  BIGINT REFERENCES videos(id) ON DELETE SET NULL,
    scheduled_publish  TIMESTAMPTZ,
    attempt           INTEGER NOT NULL DEFAULT 0,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at          TIMESTAMPTZ,
    finished_at            TIMESTAMPTZ,
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX videos_status_idx ON videos (status, id);
CREATE INDEX videos_channel_idx ON videos (channel_id, id);

CREATE TABLE video_events (
    id        BIGSERIAL PRIMARY KEY,
    video_id  BIGINT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    event      TEXT NOT NULL,
    description  TEXT NOT NULL DEFAULT '',
    time     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX video_events_video_idx ON video_events (video_id, id);
