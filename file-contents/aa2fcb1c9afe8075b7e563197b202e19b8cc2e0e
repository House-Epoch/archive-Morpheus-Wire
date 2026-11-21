-- Each project receives an immutable UUID identity. Existing primary IDs and all
-- project-scoped rows remain untouched; legacy_id preserves old name-derived links.
alter table sa_projects add column if not exists identity_id text;
alter table sa_projects add column if not exists legacy_id text;
update sa_projects
set identity_id = coalesce(identity_id, case
      when id ~ '^project_[a-f0-9]{32}$' then id
      else 'project_' || replace(gen_random_uuid()::text, '-', '')
    end),
    legacy_id = coalesce(legacy_id, id);
alter table sa_projects alter column identity_id set default ('project_' || replace(gen_random_uuid()::text, '-', ''));
alter table sa_projects alter column identity_id set not null;
create unique index if not exists sa_projects_identity_id_uidx on sa_projects (identity_id);
create unique index if not exists sa_projects_legacy_id_uidx
  on sa_projects (legacy_id)
  where legacy_id is not null;
