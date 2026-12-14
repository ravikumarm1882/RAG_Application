-- Apply after 008 as migration owner. Conversion is an offline application step.
BEGIN;
ALTER TABLE docgems.profiles ADD COLUMN IF NOT EXISTS protected bytea;
ALTER TABLE docgems.sessions ADD COLUMN IF NOT EXISTS protected bytea;
ALTER TABLE docgems.conversations ADD COLUMN IF NOT EXISTS protected bytea;
ALTER TABLE docgems.turns ADD COLUMN IF NOT EXISTS protected bytea;
GRANT UPDATE(device,protected) ON docgems.sessions TO docgems_backend;
GRANT UPDATE(protected) ON docgems.conversations TO docgems_backend;
GRANT UPDATE(question,response,protected) ON docgems.turns TO docgems_backend;
GRANT USAGE ON SEQUENCE docgems.turns_id_seq TO docgems_backend;

-- A single verifier controls the entire database. No encryption keys live here.
CREATE TABLE IF NOT EXISTS docgems.encryption_state (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    verifier bytea
);
INSERT INTO docgems.encryption_state DEFAULT VALUES ON CONFLICT DO NOTHING;
REVOKE ALL ON docgems.encryption_state FROM PUBLIC;
GRANT SELECT, UPDATE(verifier) ON docgems.encryption_state TO docgems_backend;
ALTER TABLE docgems.encryption_state ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS backend ON docgems.encryption_state;
CREATE POLICY backend ON docgems.encryption_state TO docgems_backend USING (true) WITH CHECK (true);

-- Encrypted profiles already store the registration digest in the unique email column.
CREATE OR REPLACE FUNCTION docgems.queue_account_deletion() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF OLD.id::text IS DISTINCT FROM current_setting('docgems.account', true)
       OR NOT EXISTS (SELECT 1 FROM docgems.sessions
                      WHERE user_id = OLD.id AND digest = current_setting('docgems.delete_session', true)
                        AND expires_at > now() AND created_at > now() - interval '15 minutes') THEN
        RETURN OLD;
    END IF;
    INSERT INTO docgems.account_deletions(user_id, email_digest)
    VALUES (OLD.id, CASE WHEN OLD.protected IS NULL THEN encode(sha256(convert_to(OLD.email, 'UTF8')), 'hex')
                         ELSE OLD.email END);
    RETURN OLD;
END;
$$;
REVOKE ALL ON FUNCTION docgems.queue_account_deletion() FROM PUBLIC;
COMMIT;
