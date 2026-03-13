-- 011_world_field_expansion.sql
-- Remap world_context JSONB keys in world_configs table:
--   time_period → era
--   technology_level → advancements
--   cultural_context → cultures
-- Add new empty fields: principles, lore
-- Keep visual fields unchanged: clothing_norms, architecture_style, color_palette, lighting_style, mood

-- Idempotent: only renames keys if old key exists and new key doesn't

UPDATE world_configs
SET config = jsonb_set(
  jsonb_set(
    jsonb_set(
      jsonb_set(
        jsonb_set(
          -- Start with current config
          config,
          -- Add 'principles' if missing
          '{world_context,principles}',
          COALESCE(config->'world_context'->'principles', '""'::jsonb),
          true
        ),
        -- Add 'lore' if missing
        '{world_context,lore}',
        COALESCE(config->'world_context'->'lore', '""'::jsonb),
        true
      ),
      -- Remap time_period → era (copy value, keep old for transition)
      '{world_context,era}',
      COALESCE(config->'world_context'->'era', config->'world_context'->'time_period', '""'::jsonb),
      true
    ),
    -- Remap technology_level → advancements
    '{world_context,advancements}',
    COALESCE(config->'world_context'->'advancements', config->'world_context'->'technology_level', '""'::jsonb),
    true
  ),
  -- Remap cultural_context → cultures
  '{world_context,cultures}',
  COALESCE(config->'world_context'->'cultures', config->'world_context'->'cultural_context', '""'::jsonb),
  true
)
WHERE config->'world_context' IS NOT NULL;
