import { expect, it } from 'vitest';
import { AudioPlacementSchema } from './audio.js';

it('rejects audio trim overflow and fades longer than the placed audio', () => {
  const id='00000000-0000-4000-8000-000000000001';
  const placement={id,revision_id:id,schema_version:'1.0',production_id:id,track_id:id,source_artifact:{record_type:'Artifact',id,revision_id:id},source_duration_ticks:48000,source_in_tick:0,source_out_tick:24000,start_tick:24000,gain_db:0,muted:false,fade_in_ticks:0,fade_out_ticks:0};
  expect(AudioPlacementSchema.safeParse(placement).success).toBe(true);
  expect(AudioPlacementSchema.safeParse({...placement,source_out_tick:72000}).success).toBe(false);
  expect(AudioPlacementSchema.safeParse({...placement,source_in_tick:24000}).success).toBe(false);
  expect(AudioPlacementSchema.safeParse({...placement,fade_in_ticks:24000,fade_out_ticks:1}).success).toBe(false);
});
