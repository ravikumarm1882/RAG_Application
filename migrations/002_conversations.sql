-- Run after 001_accounts.sql as the migration owner.
BEGIN;
CREATE TABLE IF NOT EXISTS docgems.conversations (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES docgems.profiles(id) ON DELETE CASCADE,
    title text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 100),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (user_id, id)
);
CREATE INDEX IF NOT EXISTS recent_chats ON docgems.conversations(user_id, updated_at DESC, id);
CREATE TABLE IF NOT EXISTS docgems.turns (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id uuid NOT NULL,
    conversation_id uuid NOT NULL,
    question text NOT NULL CHECK (length(question) BETWEEN 1 AND 2000),
    action text NOT NULL CHECK (action IN ('retrieve', 'ask')),
    response jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (user_id, conversation_id)
        REFERENCES docgems.conversations(user_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS conversation_order ON docgems.turns(user_id, conversation_id, id);
REVOKE ALL ON docgems.conversations, docgems.turns FROM PUBLIC;
GRANT SELECT, INSERT, DELETE, UPDATE(title, updated_at) ON docgems.conversations TO docgems_backend;
GRANT SELECT, INSERT ON docgems.turns TO docgems_backend;
ALTER TABLE docgems.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE docgems.turns ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS own_chats ON docgems.conversations;
DROP POLICY IF EXISTS own_turns ON docgems.turns;
CREATE POLICY own_chats ON docgems.conversations TO docgems_backend
    USING (user_id = nullif(current_setting('docgems.account', true), '')::uuid);
CREATE POLICY own_turns ON docgems.turns TO docgems_backend
    USING (user_id = nullif(current_setting('docgems.account', true), '')::uuid);
COMMIT;
