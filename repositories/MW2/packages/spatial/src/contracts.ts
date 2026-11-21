import { z } from 'zod';
import { RigPoseSchema } from './rigs.js';

export const SPATIAL_VERSION = 'msr-1.0.0' as const;
export const TICKS_PER_SECOND = 24_000;
const id = z.string().uuid();
const finite = z.number().finite();
const dimension = finite.positive().max(10_000);
const tick = z.number().int().nonnegative().safe();
export const Vector3Schema = z.tuple([finite, finite, finite]);
export const QuaternionSchema = z.tuple([finite, finite, finite, finite]).refine(q => Math.abs(Math.hypot(...q) - 1) <= 0.000001, 'Quaternion must be normalized');
export const TransformSchema = z.object({position: Vector3Schema, quaternion: QuaternionSchema, scale: z.tuple([dimension, dimension, dimension])}).strict();
const opening = z.object({id, wall: z.enum(['north','south','east','west']), offset: finite.nonnegative(), bottom: finite.nonnegative(), width: dimension, height: dimension}).strict();
export const GeometrySchema = z.discriminatedUnion('kind', [
  z.object({kind:z.literal('model'),representation_id:id,representation_revision_id:id,artifact_id:id,artifact_revision_id:id}).strict(),
  z.object({kind:z.literal('box'),width:dimension,height:dimension,depth:dimension}).strict(),
  z.object({kind:z.literal('sphere'),radius:dimension}).strict(),
  z.object({kind:z.literal('cylinder'),radius:dimension,height:dimension}).strict(),
  z.object({kind:z.literal('room'),width:dimension,depth:dimension,height:dimension,wall_thickness:dimension,floor:z.boolean(),ceiling:z.boolean(),openings:z.array(opening).max(64)}).strict(),
]);
export const AttachmentSocketSchema = z.object({key:z.string().trim().min(1).max(64),role:z.enum(['grasp','seat','mount','ground','look','contact']),offset:Vector3Schema,quaternion:QuaternionSchema,radius_m:z.number().finite().positive().max(5)}).strict();
export type AttachmentSocket=z.infer<typeof AttachmentSocketSchema>;
export const SceneNodeSchema = z.object({id,name:z.string().trim().min(1).max(120),entity_id:id.nullable(),entity_revision_id:id.nullable(),parent_id:id.nullable(),geometry:GeometrySchema,transform:TransformSchema,color:z.string().regex(/^#[a-fA-F0-9]{6}$/),visible:z.boolean(),semantic_role:z.enum(['structure','prop','cast_blockout','cast_representation','landmark']),rig_pose:RigPoseSchema.optional(),attachment_sockets:z.array(AttachmentSocketSchema).max(32).optional()}).strict();
export const CameraSchema = z.object({name:z.string().trim().min(1).max(120),position:Vector3Schema,quaternion:QuaternionSchema,fov:finite.min(10).max(120),near:finite.positive(),far:finite.positive(),aspect:finite.min(0.2).max(5)}).strict().refine(c=>c.far>c.near,'Far plane must follow near plane');
export const SceneDraftSchema = z.object({schema_version:z.literal('1.0'),evaluator_version:z.literal(SPATIAL_VERSION),nodes:z.array(SceneNodeSchema).max(500),camera:CameraSchema,background:z.string().regex(/^#[a-fA-F0-9]{6}$/)}).strict().superRefine((scene,ctx)=>{
  const ids=new Set<string>();
  for(const [i,node] of scene.nodes.entries()){
    if(ids.has(node.id))ctx.addIssue({code:'custom',path:['nodes',i,'id'],message:'Duplicate instance identity'});
    ids.add(node.id);
    if((node.entity_id===null)!==(node.entity_revision_id===null))ctx.addIssue({code:'custom',path:['nodes',i,'entity_id'],message:'Entity and revision must be pinned together'});
    const g=node.geometry;
    if(node.rig_pose&&g.kind!=='model')ctx.addIssue({code:'custom',path:['nodes',i,'rig_pose'],message:'Joint pose requires a compatible model artifact'});
    if(g.kind==='room'){
      if(g.wall_thickness*2>=Math.min(g.width,g.depth))ctx.addIssue({code:'custom',path:['nodes',i,'geometry'],message:'Wall thickness must leave a navigable interior'});
      const openingIds=new Set<string>();
      for(const [j,o] of g.openings.entries()){
        const width=o.wall==='north'||o.wall==='south'?g.width:g.depth;
        if(o.offset+o.width>width||o.bottom+o.height>g.height)ctx.addIssue({code:'custom',path:['nodes',i,'geometry','openings',j],message:'Opening must fit wholly within its wall'});
        if(openingIds.has(o.id))ctx.addIssue({code:'custom',path:['nodes',i,'geometry','openings',j],message:'Duplicate opening identity'});
        openingIds.add(o.id);
        for(const prior of g.openings.slice(0,j))if(prior.wall===o.wall&&o.offset<prior.offset+prior.width&&o.offset+o.width>prior.offset&&o.bottom<prior.bottom+prior.height&&o.bottom+o.height>prior.bottom)ctx.addIssue({code:'custom',path:['nodes',i,'geometry','openings',j],message:'Openings must not overlap'});
      }
    }
  }
  const nodes=new Map(scene.nodes.map(n=>[n.id,n]));
  for(const [i,node] of scene.nodes.entries()){
    const path=new Set([node.id]);let parent=node.parent_id;
    while(parent){
      if(!nodes.has(parent)){ctx.addIssue({code:'custom',path:['nodes',i,'parent_id'],message:'Parent instance is missing'});break;}
      if(path.has(parent)){ctx.addIssue({code:'custom',path:['nodes',i,'parent_id'],message:'Parent cycle is not permitted'});break;}
      path.add(parent);parent=nodes.get(parent)!.parent_id;
    }
  }
});
export const StoryboardEntrySchema = z.object({id,moment_id:id,moment_revision_id:id,duration_ticks:tick.refine(t=>t>0,'Duration must be positive'),transition:z.enum(['cut','hold','continuous'])}).strict();
export const DialogueCueSchema=z.object({id,dialogue_id:id,dialogue_revision_id:id,entry_id:id,offset_ticks:tick,duration_ticks:tick.refine(t=>t>0),enabled:z.boolean()}).strict();
export const StoryboardSchema=z.object({entries:z.array(StoryboardEntrySchema).max(1000),cues:z.array(DialogueCueSchema).max(3000)}).strict().superRefine((value,ctx)=>{
  const ids=new Set<string>();let total=0;
  for(const [i,entry] of value.entries.entries()){if(ids.has(entry.id))ctx.addIssue({code:'custom',path:['entries',i,'id'],message:'Duplicate entry identity'});ids.add(entry.id);total+=entry.duration_ticks;}
  if(!Number.isSafeInteger(total))ctx.addIssue({code:'custom',path:['entries'],message:'Timeline exceeds safe integer time'});
  const cueIds=new Set<string>();
  for(const [i,cue] of value.cues.entries()){
    if(cueIds.has(cue.id))ctx.addIssue({code:'custom',path:['cues',i,'id'],message:'Duplicate cue identity'});cueIds.add(cue.id);
    if(!Number.isSafeInteger(cue.offset_ticks+cue.duration_ticks))ctx.addIssue({code:'custom',path:['cues',i],message:'Cue exceeds safe integer time'});
  }
});
export type SceneDraft=z.infer<typeof SceneDraftSchema>;
export type SceneNode=z.infer<typeof SceneNodeSchema>;
export type SpatialCamera=z.infer<typeof CameraSchema>;
export type Storyboard=z.infer<typeof StoryboardSchema>;
export type StoryboardEntry=z.infer<typeof StoryboardEntrySchema>;
export type DialogueCue=z.infer<typeof DialogueCueSchema>;
export type Geometry=z.infer<typeof GeometrySchema>;
export const SaveSceneSchema=z.object({expected_revision_id:id.nullable(),scene:SceneDraftSchema}).strict();
export const SaveStoryboardSchema=z.object({expected_revision_id:id.nullable(),storyboard:StoryboardSchema}).strict();
export const CaptureMomentSchema=z.object({name:z.string().trim().min(1).max(120),expected_scene_revision_id:id,scene:SceneDraftSchema,capture_png:z.string().max(7_000_000),event_id:id.nullable(),origin_entry_id:id.nullable(),expected_storyboard_revision_id:id.nullable(),moment_id:id.nullable()}).strict();

export function emptyScene():SceneDraft{return {schema_version:'1.0',evaluator_version:SPATIAL_VERSION,nodes:[],background:'#151923',camera:{name:'Camera 1',position:[0,3,10],quaternion:[-0.09853761796664216,0,0,0.9951333266680701],fov:45,near:0.1,far:2000,aspect:16/9}};}
export function resolveStoryboard(input:Storyboard){
  const storyboard=StoryboardSchema.parse(input);let cursor=0;
  const entries=storyboard.entries.map(entry=>{const start_tick=cursor;cursor+=entry.duration_ticks;return {...entry,start_tick,end_tick:cursor};});
  const byId=new Map(entries.map(e=>[e.id,e]));
  const cues=storyboard.cues.map(cue=>{const entry=byId.get(cue.entry_id);const conflict=!entry?'orphan_entry':cue.offset_ticks+cue.duration_ticks>entry.duration_ticks?'outside_entry':null;return {...cue,start_tick:entry?entry.start_tick+cue.offset_ticks:null,end_tick:entry?entry.start_tick+cue.offset_ticks+cue.duration_ticks:null,conflict};});
  return {entries,cues,duration_ticks:cursor,conflicts:cues.filter(c=>c.enabled&&c.conflict)};
}
