-- Runtime-owned tenant/project cursor repair. No existing row or RLS policy is
-- removed. Legacy cursors have unknown project scope and remain audit evidence;
-- their watermark must never be copied into a newly scoped project cursor.
BEGIN;
ALTER TABLE runtime_private.outbox_delivery_cursors
  ADD COLUMN IF NOT EXISTS project_id text NOT NULL DEFAULT '__legacy_unscoped__';
ALTER TABLE runtime_private.outbox_delivery_cursors ALTER COLUMN project_id DROP DEFAULT;
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM pg_constraint c
    WHERE c.conrelid='runtime_private.outbox_delivery_cursors'::regclass
      AND c.contype='p'
      AND pg_get_constraintdef(c.oid) <> 'PRIMARY KEY (owner_auth_id, project_id, consumer_name, producer_domain)'
  ) THEN
    ALTER TABLE runtime_private.outbox_delivery_cursors DROP CONSTRAINT outbox_delivery_cursors_pkey;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint c
    WHERE c.conrelid='runtime_private.outbox_delivery_cursors'::regclass AND c.contype='p'
  ) THEN
    ALTER TABLE runtime_private.outbox_delivery_cursors
      ADD CONSTRAINT outbox_delivery_cursors_pkey PRIMARY KEY (owner_auth_id, project_id, consumer_name, producer_domain);
  END IF;
END $$;
COMMIT;
-- Delivery resumes from each owned event's pending/acknowledged state, not from
-- last_event_id. Already acknowledged historical events are not recertified.
-- After scoped rows exist, rollback is compatible application code retaining
-- this key; collapsing back to the legacy key would merge/delete progress.
