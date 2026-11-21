import { randomUUID } from 'node:crypto';
import { describe,it,expect } from 'vitest';
import { Raycaster,Vector3 } from 'three';
import { SceneDraftSchema, emptyScene, resolveStoryboard, type SceneNode, type Storyboard } from './contracts.js';
import { evaluateScene,disposeScene } from './evaluator.js';

const node=(overrides:Partial<SceneNode>={}):SceneNode=>({id:randomUUID(),name:'Unit geometry',entity_id:null,entity_revision_id:null,parent_id:null,geometry:{kind:'box',width:1,height:1,depth:1},transform:{position:[0,0,0],quaternion:[0,0,0,1],scale:[1,1,1]},color:'#aabbcc',visible:true,semantic_role:'structure',...overrides});
describe('MSR construction and spatial ownership',()=>{
 it('evaluates independent occurrences with pinned parent transforms reproducibly',()=>{
  const parent=node({transform:{position:[8,0,0],quaternion:[0,0,0,1],scale:[1,1,1]}}),child=node({parent_id:parent.id});
  const input={...emptyScene(),nodes:[parent,child]},a=evaluateScene(input),b=evaluateScene(input);
  expect(a.bounds).toEqual(b.bounds);expect(a.instances.get(child.id)!.getWorldPosition(new Vector3()).x).toBe(8);expect(child.transform.position).toEqual([0,0,0]);disposeScene(a.root);disposeScene(b.root);
 });
 it('rejects cycles, missing parents, non-normalized rotations and inverted scale',()=>{
  const a=node(),b=node({parent_id:a.id});a.parent_id=b.id;
  expect(SceneDraftSchema.safeParse({...emptyScene(),nodes:[a,b]}).success).toBe(false);
  expect(SceneDraftSchema.safeParse({...emptyScene(),nodes:[node({parent_id:randomUUID()})]}).success).toBe(false);
  expect(SceneDraftSchema.safeParse({...emptyScene(),nodes:[node({transform:{position:[0,0,0],quaternion:[0,0,0,2],scale:[1,1,1]}})]}).success).toBe(false);
  expect(SceneDraftSchema.safeParse({...emptyScene(),nodes:[node({transform:{position:[0,0,0],quaternion:[0,0,0,1],scale:[-1,1,1]}})]}).success).toBe(false);
 });
 it('creates an actual traversable doorway, with solid walls beside and above it',()=>{
  const room=node({geometry:{kind:'room',width:8,depth:6,height:3,wall_thickness:0.2,floor:true,ceiling:false,openings:[{id:randomUUID(),wall:'south',offset:3.5,bottom:0,width:1,height:2.1}]}});
  const evaluated=evaluateScene({...emptyScene(),nodes:[room]});
  const ray=(x:number,y:number)=>new Raycaster(new Vector3(x,y,4),new Vector3(0,0,-1),0,2).intersectObject(evaluated.root,true);
  expect(ray(0,1)).toHaveLength(0);expect(ray(1,1).length).toBeGreaterThan(0);expect(ray(0,2.6).length).toBeGreaterThan(0);disposeScene(evaluated.root);
 });
 it('rejects impossible or overlapping openings and unknown construction operations',()=>{
  const o={id:randomUUID(),wall:'south' as const,offset:0,bottom:0,width:1,height:2};
  const room=node({geometry:{kind:'room',width:8,depth:6,height:3,wall_thickness:0.2,floor:true,ceiling:false,openings:[o,{...o,id:randomUUID(),offset:0.5}]}});
  expect(SceneDraftSchema.safeParse({...emptyScene(),nodes:[room]}).success).toBe(false);
  expect(SceneDraftSchema.safeParse({...emptyScene(),nodes:[{...node(),geometry:{kind:'execute_javascript',code:'alert(1)'}}]}).success).toBe(false);
 });
});
describe('stable storyboard placement and cue anchoring',()=>{
 it('retimes attached dialogue when reordered while preserving reusable moment identity',()=>{
  const shared=randomUUID();const a={id:randomUUID(),moment_id:shared,moment_revision_id:randomUUID(),duration_ticks:48_000,transition:'cut' as const},b={...a,id:randomUUID(),duration_ticks:96_000};
  const board:Storyboard={entries:[a,b],cues:[{id:randomUUID(),dialogue_id:randomUUID(),dialogue_revision_id:randomUUID(),entry_id:a.id,offset_ticks:100,duration_ticks:10_000,enabled:true}]};
  expect(resolveStoryboard(board).cues[0]!.start_tick).toBe(100);
  const reordered=resolveStoryboard({...board,entries:[b,a]});expect(reordered.cues[0]!.start_tick).toBe(96_100);expect(reordered.duration_ticks).toBe(144_000);expect(board.entries[0]!.id).toBe(a.id);
 });
 it('exposes orphaned and out-of-range dialogue after a timing edit',()=>{
  const entry={id:randomUUID(),moment_id:randomUUID(),moment_revision_id:randomUUID(),duration_ticks:100,transition:'cut' as const};const cue={id:randomUUID(),dialogue_id:randomUUID(),dialogue_revision_id:randomUUID(),entry_id:entry.id,offset_ticks:90,duration_ticks:30,enabled:true};
  expect(resolveStoryboard({entries:[entry],cues:[cue]}).conflicts[0]!.conflict).toBe('outside_entry');
  expect(resolveStoryboard({entries:[],cues:[cue]}).conflicts[0]!.conflict).toBe('orphan_entry');
  expect(resolveStoryboard({entries:[],cues:[{...cue,enabled:false}]}).conflicts).toHaveLength(0);
 });
});
