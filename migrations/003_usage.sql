-- Run as migration owner after 002_conversations.sql.
BEGIN;
CREATE TABLE IF NOT EXISTS docgems.daily_usage (
    user_id uuid NOT NULL REFERENCES docgems.profiles(id) ON DELETE CASCADE,
    usage_day date NOT NULL,
    questions bigint NOT NULL DEFAULT 0 CHECK (questions >= 0),
    tokens bigint NOT NULL DEFAULT 0 CHECK (tokens >= 0),
    PRIMARY KEY (user_id, usage_day)
);
REVOKE ALL ON docgems.daily_usage FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE(questions, tokens) ON docgems.daily_usage TO docgems_backend;
ALTER TABLE docgems.daily_usage ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS own_usage ON docgems.daily_usage;
CREATE POLICY own_usage ON docgems.daily_usage TO docgems_backend
    USING (user_id = nullif(current_setting('docgems.account', true), '')::uuid);
COMMIT;
