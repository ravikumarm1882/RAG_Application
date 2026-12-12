-- Run after 004_admin.sql as migration owner. Existing data is retained.
BEGIN;
ALTER TABLE docgems.profiles
    ADD COLUMN IF NOT EXISTS history_enabled boolean NOT NULL DEFAULT true,
    ADD COLUMN IF NOT EXISTS retention_days integer NOT NULL DEFAULT 0 CHECK (retention_days BETWEEN 0 AND 3650),
    ADD COLUMN IF NOT EXISTS privacy_version text,
    ADD COLUMN IF NOT EXISTS privacy_accepted_at timestamptz;
ALTER TABLE docgems.sessions
    ADD COLUMN IF NOT EXISTS session_id uuid NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN IF NOT EXISTS device text NOT NULL DEFAULT 'Unknown browser';
CREATE UNIQUE INDEX IF NOT EXISTS sessions_public_id ON docgems.sessions(session_id);
-- The older backend policy permits all rows. Restrict DELETE to the
-- transaction's authenticated session, independently of the application filter.
DROP POLICY IF EXISTS own_profile_delete ON docgems.profiles;
CREATE POLICY own_profile_delete ON docgems.profiles AS RESTRICTIVE FOR DELETE TO docgems_backend
    USING (EXISTS (SELECT 1 FROM docgems.sessions s WHERE s.user_id = profiles.id
                   AND s.digest = current_setting('docgems.delete_session', true)
                   AND s.expires_at > now()));
GRANT DELETE ON docgems.profiles TO docgems_backend;
COMMIT;
