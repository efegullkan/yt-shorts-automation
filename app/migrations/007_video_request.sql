-- 007: optional request entered when generating a video (topic idea, direction, tone) — passed to the AI pipeline

ALTER TABLE videos ADD COLUMN request TEXT NOT NULL DEFAULT '';
