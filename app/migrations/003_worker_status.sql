-- 003: live status of the worker (for the "Live" page in the dashboard and the indicator in the top bar)

CREATE TABLE worker_status (
    name          TEXT PRIMARY KEY,
    status       TEXT NOT NULL DEFAULT 'pending',
    video_id    BIGINT,
    stage       TEXT NOT NULL DEFAULT '',
    detail       TEXT NOT NULL DEFAULT '',
    progress    REAL,
    start   TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_signal  TIMESTAMPTZ NOT NULL DEFAULT now()
);
