-- Apply as migration owner after 010. Defaults require no backfill.
BEGIN;
CREATE TABLE IF NOT EXISTS docgems.user_preferences (
    user_id uuid PRIMARY KEY REFERENCES docgems.profiles(id) ON DELETE CASCADE,
    settings text NOT NULL,
    protected bytea,
    version bigint NOT NULL CHECK (version > 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (protected IS NULL OR settings = '-')
);
ALTER TABLE docgems.user_preferences ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON docgems.user_preferences FROM PUBLIC;
DROP POLICY IF EXISTS personal_settings ON docgems.user_preferences;
CREATE POLICY personal_settings ON docgems.user_preferences TO docgems_backend
    USING (user_id = NULLIF(current_setting('docgems.account', true), '')::uuid)
    WITH CHECK (user_id = NULLIF(current_setting('docgems.account', true), '')::uuid);
GRANT SELECT, INSERT, UPDATE ON docgems.user_preferences TO docgems_backend;
COMMIT;
