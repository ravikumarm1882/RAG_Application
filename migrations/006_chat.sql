-- Apply after 005_privacy.sql. Existing conversations stay active.
BEGIN;
ALTER TABLE docgems.conversations
    ADD COLUMN IF NOT EXISTS pinned boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS archived boolean NOT NULL DEFAULT false;
ALTER TABLE docgems.turns
    ADD COLUMN IF NOT EXISTS feedback smallint CHECK (feedback IN (-1,1)),
    ADD COLUMN IF NOT EXISTS revision text CHECK (length(revision) BETWEEN 1 AND 6000);
GRANT UPDATE(pinned, archived) ON docgems.conversations TO docgems_backend;
GRANT UPDATE(feedback, revision) ON docgems.turns TO docgems_backend;
COMMIT;
