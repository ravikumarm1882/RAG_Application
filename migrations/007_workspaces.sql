-- Existing conversations stay in the original library. Run after 006_chat.sql.
BEGIN;
ALTER TABLE docgems.conversations ADD COLUMN IF NOT EXISTS workspace text NOT NULL DEFAULT 'default';
ALTER TABLE docgems.conversations ALTER COLUMN workspace SET DEFAULT
    coalesce(nullif(current_setting('docgems.workspace', true), ''), 'default');
CREATE INDEX IF NOT EXISTS workspace_history
    ON docgems.conversations(user_id, workspace, pinned DESC, updated_at DESC);

-- Account-wide retention and privacy exports set account only. Chat requests
-- additionally set workspace for the transaction. Existing owner policies still apply.
DROP POLICY IF EXISTS workspace_chats ON docgems.conversations;
CREATE POLICY workspace_chats ON docgems.conversations AS RESTRICTIVE TO docgems_backend
    USING (nullif(current_setting('docgems.workspace', true), '') IS NULL
           OR workspace = current_setting('docgems.workspace', true));
DROP POLICY IF EXISTS workspace_turns ON docgems.turns;
CREATE POLICY workspace_turns ON docgems.turns AS RESTRICTIVE TO docgems_backend
    USING (EXISTS (SELECT 1 FROM docgems.conversations c
                   WHERE c.id = turns.conversation_id AND c.user_id = turns.user_id));
COMMIT;
