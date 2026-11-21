---
permalink: luna-portal/repos/morpheus-media/deployment/readme
title: README
type: note
---

# Existing deployment reconciliation

Fresh databases apply the normal migration chain. Existing UUID-era deployments
must not run the old v14/v15 destructive reset scripts.

upgrade_legacy_media.sql installs the same v14 media contract while preserving
OAuth tokens, client registrations, provider credentials and receipts. It refuses
nonempty legacy media/job/link tables. It archives old empty tables and functions
in legacy_mwcp (no anon/authenticated access) instead of deleting them. Story Atom
projects and graphs are untouched. It also maps canonical Story Atom users to
their existing provider-auth UUIDs at the SQL boundary.

upgrade_story_atom_owner_bridge.sql: apply after upgrade_legacy_media.sql (and after
20261022000000_mwcp_shared_oauth_resource_binding.sql if it is present). Story Atom
records the auth uuid in sa_users.auth_subject, which upgrade_legacy_media.sql's owner
lookup did not read; the bridge makes sa_provider_auth_owner fall back to it and gives
mwcp_oauth the same owner mapping. Idempotent; works with or without the auth_subject column.

Apply v16 and v17 after this upgrade when their functions/tables are absent.
Do not apply v15: its truncation would invalidate installed connections.

Rollback before new media is created: restore archived relations/functions in a
transaction and redeploy the prior media service. After media has been created,
perform an explicit conversion; never discard outputs to roll back.