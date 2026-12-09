-- 006: a second voice for foreign-language words in the narration (e.g. Turkish narration + German words in a German voice)

ALTER TABLE channels ADD COLUMN foreign_voice TEXT NOT NULL DEFAULT '';
