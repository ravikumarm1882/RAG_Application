-- psql on a representative isolated copy, using an authorized member UUID and workspace key.
-- Example: psql ... -v account=... -v workspace=default -f scripts/workspace_plans.sql
BEGIN READ ONLY;
SET LOCAL statement_timeout='10s';
SELECT set_config('docgems.account', :'account',true), set_config('docgems.workspace', :'workspace',true);
EXPLAIN (ANALYZE,BUFFERS)
SELECT id FROM docgems.conversations WHERE user_id=:'account'::uuid AND workspace=:'workspace' AND archived=false
ORDER BY pinned DESC,updated_at DESC,id LIMIT 25;
EXPLAIN (ANALYZE,BUFFERS)
SELECT id FROM docgems.conversations WHERE user_id=:'account'::uuid AND workspace=:'workspace'
ORDER BY updated_at DESC,id LIMIT 5;
ROLLBACK;
