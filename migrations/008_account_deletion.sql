-- Apply as migration owner after 007. Only a committed profile deletion queues work.
BEGIN;
CREATE TABLE IF NOT EXISTS docgems.account_deletions (
    user_id uuid PRIMARY KEY,
    email_digest text,
    requested_at timestamptz NOT NULL DEFAULT now(),
    attempts integer NOT NULL DEFAULT 0,
    files_done boolean NOT NULL DEFAULT false,
    auth_done boolean NOT NULL DEFAULT false,
    CHECK ((email_digest IS NULL) = (files_done AND auth_done))
);
REVOKE ALL ON docgems.account_deletions FROM PUBLIC;
GRANT SELECT, UPDATE (attempts, files_done, auth_done, email_digest)
    ON docgems.account_deletions TO docgems_backend;
-- Sign-in checks retired IDs and the worker processes jobs across accounts.
ALTER TABLE docgems.account_deletions ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS deletion_read ON docgems.account_deletions;
CREATE POLICY deletion_read ON docgems.account_deletions
    FOR SELECT TO docgems_backend USING (true);
DROP POLICY IF EXISTS deletion_update ON docgems.account_deletions;
CREATE POLICY deletion_update ON docgems.account_deletions
    FOR UPDATE TO docgems_backend USING (email_digest IS NOT NULL) WITH CHECK (true);
CREATE INDEX IF NOT EXISTS pending_deletions ON docgems.account_deletions(email_digest)
    WHERE email_digest IS NOT NULL;

CREATE OR REPLACE FUNCTION docgems.queue_account_deletion() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    -- A maintenance DELETE must never request an external identity deletion.
    IF OLD.id::text IS DISTINCT FROM current_setting('docgems.account', true)
       OR NOT EXISTS (SELECT 1 FROM docgems.sessions
                      WHERE user_id = OLD.id AND digest = current_setting('docgems.delete_session', true)
                        AND expires_at > now() AND created_at > now() - interval '15 minutes') THEN
        RETURN OLD;
    END IF;
    INSERT INTO docgems.account_deletions(user_id, email_digest)
    VALUES (OLD.id, encode(sha256(convert_to(OLD.email, 'UTF8')), 'hex'));
    RETURN OLD;
END;
$$;
REVOKE ALL ON FUNCTION docgems.queue_account_deletion() FROM PUBLIC;
DROP TRIGGER IF EXISTS queue_account_deletion ON docgems.profiles;
CREATE TRIGGER queue_account_deletion BEFORE DELETE ON docgems.profiles
    FOR EACH ROW EXECUTE FUNCTION docgems.queue_account_deletion();
COMMIT;
