import { randomUUID } from 'node:crypto';
import { describe,it,expect } from 'vitest';
import { emptyScene } from './contracts.js';
import { evaluateMotionFrame,MotionPlanSchema,type MotionTrack } from './motion.js';
describe('pinned deterministic motion',()=>{
 const track:MotionTrack={id:randomUUID(),entry_id:randomUUID(),target:'camera',instance_id:null,interpolation:'linear',keys:[{tick:0,position:[0,3,10],quaternion:[0,0,0,1]},{tick:24000,position:[4,3,10],quaternion:[0,1,0,0]}]};
 it('evaluates camera translation and quaternion motion at exact playback ticks without changing authoring state',()=>{
  const scene=emptyScene(),mid=evaluateMotionFrame(scene,[track],12000);expect(mid.camera.position).toEqual([2,3,10]);expect(Math.hypot(...mid.camera.quaternion)).toBeCloseTo(1);expect(mid.camera.quaternion[1]).toBeCloseTo(Math.SQRT1_2);expect(scene.camera.position).toEqual([0,3,10]);
 });
 it('honors hold without interpolating and rejects conflicting target tracks',()=>{
  expect(evaluateMotionFrame(emptyScene(),[{...track,interpolation:'hold'}],23999).camera.position).toEqual([0,3,10]);
  expect(MotionPlanSchema.safeParse({schema_version:'1.0',evaluator_version:'msr-motion-1.0.0',storyboard_revision_id:randomUUID(),tracks:[track,{...track,id:randomUUID()}]}).success).toBe(false);
 });
});
