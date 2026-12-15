-- Run as migration owner after 009 with API workers stopped. Back up first.
-- Old audit identifiers are replaced permanently. A second run preserves aliases.
BEGIN;
ALTER TABLE docgems.profiles ADD COLUMN IF NOT EXISTS audit_alias uuid NOT NULL DEFAULT gen_random_uuid();
CREATE UNIQUE INDEX IF NOT EXISTS profile_audit_alias ON docgems.profiles(audit_alias);
ALTER TABLE docgems.audit_logs ADD COLUMN IF NOT EXISTS pseudonymized boolean NOT NULL DEFAULT false;

-- Keep one alias per historical identity even when the profile no longer exists.
-- Only live profiles retain a mapping after commit.
-- Materialize once so actor and target use the same random alias within this statement.
WITH aliases AS MATERIALIZED (
    SELECT ids.uid, coalesce(p.audit_alias, gen_random_uuid()) AS alias_id
    FROM (SELECT actor AS uid FROM docgems.audit_logs WHERE NOT pseudonymized
          UNION SELECT target FROM docgems.audit_logs WHERE NOT pseudonymized) ids
    LEFT JOIN docgems.profiles p ON p.id=ids.uid
)
UPDATE docgems.audit_logs a
   SET actor=src.alias_id, target=dst.alias_id, pseudonymized=true
  FROM aliases src, aliases dst
 WHERE NOT a.pseudonymized AND a.actor=src.uid AND a.target=dst.uid;

CREATE OR REPLACE FUNCTION docgems.mask_audit_ids() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    same_identity boolean := NEW.actor = NEW.target;
BEGIN
    -- Never persist a supplied UUID for an unknown or already removed profile.
    NEW.actor := coalesce((SELECT audit_alias FROM docgems.profiles WHERE id=NEW.actor), gen_random_uuid());
    NEW.target := CASE WHEN same_identity THEN NEW.actor ELSE
        coalesce((SELECT audit_alias FROM docgems.profiles WHERE id=NEW.target), gen_random_uuid()) END;
    NEW.pseudonymized := true;
    RETURN NEW;
END;
$$;
REVOKE ALL ON FUNCTION docgems.mask_audit_ids() FROM PUBLIC;
DROP TRIGGER IF EXISTS mask_audit_ids ON docgems.audit_logs;
CREATE TRIGGER mask_audit_ids BEFORE INSERT ON docgems.audit_logs
    FOR EACH ROW EXECUTE FUNCTION docgems.mask_audit_ids();

ALTER TABLE docgems.account_deletions
    ADD COLUMN IF NOT EXISTS job_id uuid NOT NULL DEFAULT gen_random_uuid(),
    ADD COLUMN IF NOT EXISTS last_attempt_at timestamptz;
CREATE UNIQUE INDEX IF NOT EXISTS deletion_job_id ON docgems.account_deletions(job_id);
GRANT UPDATE(last_attempt_at) ON docgems.account_deletions TO docgems_backend;
COMMIT;
