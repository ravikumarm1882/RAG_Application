-- Apply as schema owner after 015. No document contents, filenames or access tokens.
BEGIN;
CREATE TABLE IF NOT EXISTS docgems.document_jobs (
    id text PRIMARY KEY,
    owner text NOT NULL,
    workspace text NOT NULL,
    actor text NOT NULL,
    state text NOT NULL,
    created double precision NOT NULL,
    due double precision NOT NULL,
    updated double precision NOT NULL,
    priority integer NOT NULL DEFAULT 0,
    attempts integer NOT NULL DEFAULT 0,
    token text NOT NULL DEFAULT '',
    report text NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS document_jobs_ready ON docgems.document_jobs(state,due,priority,created);
CREATE INDEX IF NOT EXISTS document_jobs_owner ON docgems.document_jobs(owner,workspace,created DESC);
CREATE UNIQUE INDEX IF NOT EXISTS document_jobs_exclusive ON docgems.document_jobs(owner) WHERE state='running';
REVOKE ALL ON docgems.document_jobs FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE, DELETE ON docgems.document_jobs TO docgems_backend;
COMMIT;
