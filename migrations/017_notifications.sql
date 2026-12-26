-- Apply after 016 as schema owner. No addresses, message bodies or document names.
BEGIN;
CREATE TABLE IF NOT EXISTS docgems.notification_preferences (
    user_id uuid PRIMARY KEY REFERENCES docgems.profiles(id) ON DELETE CASCADE,
    inbox_documents boolean NOT NULL DEFAULT true,
    email_documents boolean NOT NULL DEFAULT false,
    email_security boolean NOT NULL DEFAULT true,
    email_invitations boolean NOT NULL DEFAULT true
);
CREATE TABLE IF NOT EXISTS docgems.notifications (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES docgems.profiles(id) ON DELETE CASCADE,
    kind text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    seen boolean NOT NULL DEFAULT false,
    visible boolean NOT NULL DEFAULT true,
    delivery text NOT NULL DEFAULT 'off' CHECK(delivery IN ('off','pending','sending','accepted','failed')),
    due timestamptz NOT NULL DEFAULT now(),
    attempts integer NOT NULL DEFAULT 0
);
ALTER TABLE docgems.notifications DROP CONSTRAINT IF EXISTS notifications_kind_check;
ALTER TABLE docgems.notifications ADD CONSTRAINT notifications_kind_check
    CHECK(kind IN ('welcome','signin','access','invitation','complete','failed'));
CREATE INDEX IF NOT EXISTS notification_inbox ON docgems.notifications(user_id,created_at DESC,id DESC);
CREATE INDEX IF NOT EXISTS notification_delivery ON docgems.notifications(due)
    WHERE delivery IN ('pending','sending');
REVOKE ALL ON docgems.notifications,docgems.notification_preferences FROM PUBLIC;
GRANT SELECT,INSERT,UPDATE,DELETE ON docgems.notifications TO docgems_backend;
GRANT SELECT,INSERT,UPDATE ON docgems.notification_preferences TO docgems_backend;
ALTER TABLE docgems.notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE docgems.notification_preferences ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS backend ON docgems.notifications;
DROP POLICY IF EXISTS backend ON docgems.notification_preferences;
CREATE POLICY backend ON docgems.notifications TO docgems_backend USING (true) WITH CHECK (true);
CREATE POLICY backend ON docgems.notification_preferences TO docgems_backend USING (true) WITH CHECK (true);
COMMIT;
