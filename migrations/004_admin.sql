-- Run as migration owner after 003_usage.sql. Empty settings inherit server defaults.
BEGIN;
ALTER TABLE docgems.profiles ADD COLUMN IF NOT EXISTS quota_settings jsonb
    NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(quota_settings) = 'object');
COMMIT;
