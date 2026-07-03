-- Landing walkthrough block curation is stored in featured_demo_project.metadata.

update public.featured_demo_project
set metadata = coalesce(metadata, '{}'::jsonb) || jsonb_build_object(
  'walkthrough_config',
  coalesce(metadata -> 'walkthrough_config', '{}'::jsonb)
)
where singleton_key = 'featured'
  and not coalesce(metadata, '{}'::jsonb) ? 'walkthrough_config';
