insert into public.access_grants (
  email,
  role,
  permissions,
  expires_at,
  granted_by_email,
  note,
  revoked_at
)
values (
  'earljarred@gmail.com',
  'admin',
  array[
    'view_directory',
    'view_beta_news',
    'manage_members',
    'front_house',
    'manage_projects',
    'review_requests',
    'advertising_trials'
  ],
  null,
  'system@morpheuswire.local',
  'direct grant via admin',
  null
)
on conflict (email, role) do update
set
  permissions = excluded.permissions,
  expires_at = excluded.expires_at,
  granted_by_email = excluded.granted_by_email,
  note = excluded.note,
  revoked_at = null,
  updated_at = timezone('utc', now());
