-- Persist project cover_media_id, style_preset_prompt, and approved_style_explore_ids on studio_projects,
-- and vision_summary on studio_attachments so shelf covers, 6-approved style image bootstrap, and aesthetic
-- style preset prompts survive conversation history truncation and reloads. Idempotent: safe to run twice.

alter table public.studio_projects
  add column if not exists cover_media_id text,
  add column if not exists style_preset_prompt text,
  add column if not exists approved_style_explore_ids jsonb not null default '[]'::jsonb;

alter table public.studio_attachments
  add column if not exists vision_summary text;
