-- Apply after 012 as the schema owner. 013 is independent.
BEGIN;
CREATE TABLE IF NOT EXISTS docgems.organizations (
    id uuid PRIMARY KEY,
    name text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
    owner_id uuid NOT NULL UNIQUE REFERENCES docgems.profiles(id) ON DELETE RESTRICT,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS docgems.organization_members (
    org_id uuid NOT NULL REFERENCES docgems.organizations(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES docgems.profiles(id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('owner','admin','editor','viewer')),
    PRIMARY KEY (org_id,user_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_organization_owner
    ON docgems.organization_members(org_id) WHERE role='owner';
CREATE INDEX IF NOT EXISTS organizations_by_user ON docgems.organization_members(user_id,org_id);
CREATE TABLE IF NOT EXISTS docgems.organization_invites (
    id uuid PRIMARY KEY,
    org_id uuid NOT NULL REFERENCES docgems.organizations(id) ON DELETE CASCADE,
    issuer uuid NOT NULL REFERENCES docgems.profiles(id) ON DELETE CASCADE,
    proof bytea NOT NULL UNIQUE,
    role text NOT NULL CHECK (role IN ('admin','editor','viewer')),
    expires_at timestamptz NOT NULL DEFAULT now()+interval '48 hours'
);
CREATE INDEX IF NOT EXISTS invites_by_org ON docgems.organization_invites(org_id,expires_at);
CREATE TABLE IF NOT EXISTS docgems.organization_usage (
    org_id uuid NOT NULL REFERENCES docgems.organizations(id) ON DELETE CASCADE,
    usage_day date NOT NULL,
    questions bigint NOT NULL DEFAULT 0 CHECK (questions>=0),
    tokens bigint NOT NULL DEFAULT 0 CHECK (tokens>=0),
    PRIMARY KEY (org_id,usage_day)
);
ALTER TABLE docgems.organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE docgems.organization_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE docgems.organization_invites ENABLE ROW LEVEL SECURITY;
ALTER TABLE docgems.organization_usage ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS membership_lookup ON docgems.organization_members;
CREATE POLICY membership_lookup ON docgems.organization_members FOR SELECT TO docgems_backend
    USING (user_id::text=current_setting('docgems.account',true));
DROP POLICY IF EXISTS membership_scope ON docgems.organization_members;
CREATE POLICY membership_scope ON docgems.organization_members TO docgems_backend
    USING (org_id::text=current_setting('docgems.tenant',true))
    WITH CHECK (org_id::text=current_setting('docgems.tenant',true));
DROP POLICY IF EXISTS organization_list ON docgems.organizations;
CREATE POLICY organization_list ON docgems.organizations FOR SELECT TO docgems_backend
    USING (EXISTS (SELECT 1 FROM docgems.organization_members m
                   WHERE m.org_id=organizations.id AND m.user_id::text=current_setting('docgems.account',true)));
DROP POLICY IF EXISTS organization_scope ON docgems.organizations;
CREATE POLICY organization_scope ON docgems.organizations TO docgems_backend
    USING (id::text=current_setting('docgems.tenant',true))
    WITH CHECK (id::text=current_setting('docgems.tenant',true));
DROP POLICY IF EXISTS invitation_scope ON docgems.organization_invites;
CREATE POLICY invitation_scope ON docgems.organization_invites TO docgems_backend
    USING (org_id::text=current_setting('docgems.tenant',true))
    WITH CHECK (org_id::text=current_setting('docgems.tenant',true));
DROP POLICY IF EXISTS usage_scope ON docgems.organization_usage;
CREATE POLICY usage_scope ON docgems.organization_usage TO docgems_backend
    USING (org_id::text=current_setting('docgems.tenant',true))
    WITH CHECK (org_id::text=current_setting('docgems.tenant',true));
GRANT SELECT,INSERT,UPDATE ON docgems.organizations,docgems.organization_usage TO docgems_backend;
GRANT SELECT,INSERT,UPDATE,DELETE ON docgems.organization_members TO docgems_backend;
GRANT SELECT,INSERT,DELETE ON docgems.organization_invites TO docgems_backend;
COMMIT;
