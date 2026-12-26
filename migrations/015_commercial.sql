-- Apply once as schema owner after 014. Re-running preserves data.
BEGIN;
ALTER TABLE docgems.organizations DROP CONSTRAINT IF EXISTS organizations_owner_id_key;
CREATE INDEX IF NOT EXISTS organization_owners ON docgems.organizations(owner_id);
ALTER TABLE docgems.organizations ADD COLUMN IF NOT EXISTS branding text NOT NULL DEFAULT '',
 ADD COLUMN IF NOT EXISTS suspended boolean NOT NULL DEFAULT false,
 ADD COLUMN IF NOT EXISTS delete_after timestamptz,
 ADD COLUMN IF NOT EXISTS limits jsonb NOT NULL DEFAULT '{}';
ALTER TABLE docgems.organization_members ADD COLUMN IF NOT EXISTS daily_cap integer;
ALTER TABLE docgems.organization_invites ADD COLUMN IF NOT EXISTS recipient bytea;
CREATE TABLE IF NOT EXISTS docgems.team_spaces (
 org_id uuid REFERENCES docgems.organizations ON DELETE CASCADE,
 id uuid NOT NULL, name text NOT NULL, kind text NOT NULL CHECK(kind IN ('shared','team','private','document')),
 creator uuid NOT NULL, PRIMARY KEY(org_id,id)
);
CREATE TABLE IF NOT EXISTS docgems.team_grants (
 org_id uuid NOT NULL, space_id uuid NOT NULL, user_id uuid NOT NULL,
 role text NOT NULL CHECK(role IN ('viewer','editor')),
 PRIMARY KEY(org_id,space_id,user_id),
 FOREIGN KEY(org_id,space_id) REFERENCES docgems.team_spaces ON DELETE CASCADE,
 FOREIGN KEY(org_id,user_id) REFERENCES docgems.organization_members ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS docgems.member_usage (
 org_id uuid REFERENCES docgems.organizations ON DELETE CASCADE,
 user_id uuid NOT NULL, usage_day date NOT NULL, questions bigint NOT NULL,
 PRIMARY KEY(org_id,user_id,usage_day)
);
CREATE TABLE IF NOT EXISTS docgems.organization_events (
 org_id uuid REFERENCES docgems.organizations ON DELETE CASCADE,
 actor uuid NOT NULL, action text NOT NULL, target text, occurred_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS org_activity ON docgems.organization_events(org_id,occurred_at DESC);
DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['team_spaces','team_grants','member_usage','organization_events'] LOOP
  EXECUTE format('ALTER TABLE docgems.%I ENABLE ROW LEVEL SECURITY',t);
  EXECUTE format('DROP POLICY IF EXISTS tenant_access ON docgems.%I',t);
  EXECUTE format('CREATE POLICY tenant_access ON docgems.%I TO docgems_backend
    USING (org_id::text=current_setting(''docgems.tenant'',true))
    WITH CHECK (org_id::text=current_setting(''docgems.tenant'',true))',t);
  EXECUTE format('GRANT SELECT,INSERT ON docgems.%I TO docgems_backend',t);
 END LOOP;
END $$;
GRANT UPDATE,DELETE ON docgems.team_grants TO docgems_backend;
GRANT UPDATE ON docgems.member_usage TO docgems_backend;
COMMIT;
