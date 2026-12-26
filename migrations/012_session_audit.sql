-- Apply after 011 with workers stopped. Existing events keep their aliases.
BEGIN;
ALTER TABLE docgems.audit_logs ADD COLUMN IF NOT EXISTS details jsonb NOT NULL DEFAULT '{}';
ALTER TABLE docgems.sessions ADD COLUMN IF NOT EXISTS audit_context jsonb NOT NULL DEFAULT '{}';
CREATE INDEX IF NOT EXISTS audit_recent ON docgems.audit_logs(occurred_at DESC);
CREATE INDEX IF NOT EXISTS audit_target ON docgems.audit_logs(target,id DESC);
CREATE INDEX IF NOT EXISTS audit_actor ON docgems.audit_logs(actor,id DESC);
CREATE INDEX IF NOT EXISTS audit_alert ON docgems.audit_logs(occurred_at DESC) WHERE details ? 'alert';

-- One terminal event per session, including expiry and administrative revocation.
CREATE OR REPLACE FUNCTION docgems.audit_session_end() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog AS $$
DECLARE
    reason text := coalesce(nullif(current_setting('docgems.end_reason',true),''),'revoked');
    ended timestamptz := least(now(),OLD.expires_at);
BEGIN
    IF OLD.expires_at <= now() THEN reason := 'expired'; END IF;
    INSERT INTO docgems.audit_logs(occurred_at,actor,target,action,outcome,details)
    VALUES (ended,OLD.user_id,OLD.user_id,
        CASE reason WHEN 'logout' THEN 'logout' WHEN 'logout_all' THEN 'logout_all'
             WHEN 'expired' THEN 'session_expired' ELSE 'session_revoked' END,
        'allowed', OLD.audit_context || jsonb_build_object('reason',reason,
        'duration_seconds',greatest(0,floor(extract(epoch FROM ended-OLD.created_at))::bigint)));
    RETURN OLD;
END;
$$;
REVOKE ALL ON FUNCTION docgems.audit_session_end() FROM PUBLIC;
DROP TRIGGER IF EXISTS audit_session_end ON docgems.sessions;
CREATE TRIGGER audit_session_end AFTER DELETE ON docgems.sessions
    FOR EACH ROW EXECUTE FUNCTION docgems.audit_session_end();

-- The application role retains no direct DELETE permission on the audit table.
CREATE OR REPLACE FUNCTION docgems.expire_audit(days integer) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog AS $$
BEGIN
    IF days BETWEEN 30 AND 3650 THEN
        DELETE FROM docgems.audit_logs WHERE occurred_at < now() - days * interval '1 day';
    END IF;
END;
$$;
REVOKE ALL ON FUNCTION docgems.expire_audit(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION docgems.expire_audit(integer) TO docgems_backend;
COMMIT;
