-- Run as a migration owner, separately from the DocGems runtime login.
BEGIN;
CREATE SCHEMA IF NOT EXISTS docgems;
REVOKE ALL ON SCHEMA docgems FROM PUBLIC;

CREATE TABLE IF NOT EXISTS docgems.profiles (
    id uuid PRIMARY KEY,
    email text NOT NULL UNIQUE,
    display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 80),
    role text NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin','super_admin')),
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_login timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS docgems.sessions (
    digest text PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES docgems.profiles(id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS sessions_owner ON docgems.sessions (user_id,created_at DESC);
CREATE TABLE IF NOT EXISTS docgems.audit_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    actor uuid NOT NULL,
    target uuid NOT NULL,
    action text NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('allowed','denied'))
);
REVOKE ALL ON ALL TABLES IN SCHEMA docgems FROM PUBLIC;
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'docgems_backend') THEN
        CREATE ROLE docgems_backend NOLOGIN;
    END IF;
END $$;
GRANT USAGE ON SCHEMA docgems TO docgems_backend;
GRANT SELECT, INSERT, UPDATE ON docgems.profiles TO docgems_backend;
GRANT SELECT, INSERT, DELETE ON docgems.sessions TO docgems_backend;
GRANT SELECT, INSERT ON docgems.audit_logs TO docgems_backend;
ALTER TABLE docgems.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE docgems.sessions ENABLE ROW LEVEL SECURITY;
ALTER TABLE docgems.audit_logs ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS backend ON docgems.profiles;
DROP POLICY IF EXISTS backend ON docgems.sessions;
DROP POLICY IF EXISTS backend ON docgems.audit_logs;
CREATE POLICY backend ON docgems.profiles TO docgems_backend USING (true) WITH CHECK (true);
CREATE POLICY backend ON docgems.sessions TO docgems_backend USING (true) WITH CHECK (true);
CREATE POLICY backend ON docgems.audit_logs TO docgems_backend USING (true) WITH CHECK (true);
COMMIT;
