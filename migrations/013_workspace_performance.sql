-- Optional. Run after 012 as the schema owner. Run the entire script.
-- Use a quiet period because these builds temporarily block conversation writes.
CREATE INDEX IF NOT EXISTS workspace_chat_pages
    ON docgems.conversations(user_id, workspace, archived, pinned DESC, updated_at DESC, id);
CREATE INDEX IF NOT EXISTS workspace_chat_activity
    ON docgems.conversations(user_id, workspace, updated_at DESC, id);
