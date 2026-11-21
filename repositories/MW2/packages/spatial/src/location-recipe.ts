import {z} from 'zod';
import * as THREE from 'three';
import {SPATIAL_VERSION,SceneDraftSchema,type SceneDraft,type SceneNode} from './contracts.js';

/**
 * Location recipe: the small constructive vocabulary Astra speaks when blocking out a place.
 * Rooms are true voids with walls and openings; landmarks are simple massing. The recipe is
 * parametric intent; `compileLocationRecipe` turns it into deterministic scene state.
 */
const finite=z.number().finite();
const meters=finite.positive().max(500);
const key=z.string().min(1).max(64);
const label=z.string().min(1).max(120);
export const RecipeOpeningSchema=z.object({key,label,wall:z.enum(['north','south','east','west']),offset_m:finite.min(0).max(500),bottom_m:finite.min(0).max(50),width_m:meters,height_m:meters,kind:z.enum(['door','window','arch','gap'])}).strict();
export const RecipeRoomSchema=z.object({
 key,label,width_m:meters,depth_m:meters,height_m:meters,
 center_x_m:finite.min(-500).max(500),center_z_m:finite.min(-500).max(500),floor_y_m:finite.min(-100).max(100),rotation_y_degrees:finite.min(-180).max(180),
 floor:z.boolean(),ceiling:z.boolean(),openings:z.array(RecipeOpeningSchema).max(24),color:z.string().regex(/^#[a-fA-F0-9]{6}$/),
}).strict();
export const RecipeLandmarkSchema=z.object({
 key,label,shape:z.enum(['box','cylinder','sphere']),
 width_m:meters,height_m:meters,depth_m:meters,
 center_x_m:finite.min(-500).max(500),center_z_m:finite.min(-500).max(500),base_y_m:finite.min(-100).max(100),rotation_y_degrees:finite.min(-180).max(180),
 color:z.string().regex(/^#[a-fA-F0-9]{6}$/),role:z.enum(['structure','landmark','prop_placeholder']),placeholder_for_entity_key:z.string().max(64),
}).strict();
export const LocationRecipeSchema=z.object({
 summary:z.string().min(1).max(2000),
 rooms:z.array(RecipeRoomSchema).max(24),
 landmarks:z.array(RecipeLandmarkSchema).max(60),
 // Objects rather than tuples: structured-output providers reject fixed-length array schemas.
 hero_camera:z.object({position_m:z.object({x:finite,y:finite,z:finite}).strict(),look_at_m:z.object({x:finite,y:finite,z:finite}).strict(),fov_degrees:finite.min(15).max(110),rationale:z.string().max(600)}).strict(),
 ground_color:z.string().regex(/^#[a-fA-F0-9]{6}$/),
 open_questions:z.array(z.string().min(1).max(400)).max(20),
}).strict();
export type LocationRecipe=z.infer<typeof LocationRecipeSchema>;

export function validateLocationRecipe(recipe:LocationRecipe):string[]{
 const errors:string[]=[];
 const keys=[...recipe.rooms.map(r=>r.key),...recipe.landmarks.map(l=>l.key)];
 if(new Set(keys).size!==keys.length)errors.push('duplicate_recipe_key');
 if(!recipe.rooms.length&&!recipe.landmarks.length)errors.push('recipe_requires_geometry');
 for(const room of recipe.rooms){
  const t=0.2;if(t*2>=Math.min(room.width_m,room.depth_m))errors.push('room_too_small_for_walls');
  const openingKeys=room.openings.map(o=>o.key);if(new Set(openingKeys).size!==openingKeys.length)errors.push('duplicate_opening_key');
  for(const o of room.openings){const wall=o.wall==='north'||o.wall==='south'?room.width_m:room.depth_m;if(o.offset_m+o.width_m>wall+1e-6||o.bottom_m+o.height_m>room.height_m+1e-6)errors.push('opening_outside_wall');
   for(const prior of room.openings.slice(0,room.openings.indexOf(o)))if(prior.wall===o.wall&&o.offset_m<prior.offset_m+prior.width_m&&o.offset_m+o.width_m>prior.offset_m&&o.bottom_m<prior.bottom_m+prior.height_m&&o.bottom_m+o.height_m>prior.bottom_m)errors.push('openings_overlap');}
 }
 const c=recipe.hero_camera;if((['x','y','z'] as const).every(axis=>Math.abs(c.position_m[axis]-c.look_at_m[axis])<1e-6))errors.push('hero_camera_degenerate');
 return [...new Set(errors)];
}

function stableId(seed:string):string{
 // Deterministic UUID-shaped identity so recompiling the same recipe yields the same instance ids.
 let h1=0x811c9dc5,h2=0x01000193;for(const ch of seed){h1=Math.imul(h1^ch.charCodeAt(0),16777619)>>>0;h2=Math.imul(h2^ch.charCodeAt(0),2246822519)>>>0;}
 const hex=(h1.toString(16).padStart(8,'0')+h2.toString(16).padStart(8,'0')+((h1^0x5bd1e995)>>>0).toString(16).padStart(8,'0')+((h2^0x27d4eb2f)>>>0).toString(16).padStart(8,'0')).slice(0,32);
 return `${hex.slice(0,8)}-${hex.slice(8,12)}-4${hex.slice(13,16)}-8${hex.slice(17,20)}-${hex.slice(20,32)}`;
}
const yaw=(degrees:number):[number,number,number,number]=>{const q=new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0,1,0),degrees*Math.PI/180);return [q.x,q.y,q.z,q.w];};

/** Deterministic compile: recipe in, validated scene state out. Nodes are pinned to the location identity. */
export function compileLocationRecipe(recipe:LocationRecipe,entity:{id:string;revision_id:string},salt:string):SceneDraft{
 const parsed=LocationRecipeSchema.parse(recipe);
 const errors=validateLocationRecipe(parsed);if(errors.length)throw new Error(errors[0]);
 const nodes:SceneNode[]=[];
 for(const room of parsed.rooms){
  nodes.push({id:stableId(`${salt}:room:${room.key}`),name:room.label,entity_id:entity.id,entity_revision_id:entity.revision_id,parent_id:null,
   geometry:{kind:'room',width:room.width_m,depth:room.depth_m,height:room.height_m,wall_thickness:0.2,floor:room.floor,ceiling:room.ceiling,openings:room.openings.map(o=>({id:stableId(`${salt}:opening:${room.key}:${o.key}`),wall:o.wall,offset:o.offset_m,bottom:o.bottom_m,width:o.width_m,height:o.height_m}))},
   transform:{position:[room.center_x_m,room.floor_y_m,room.center_z_m],quaternion:yaw(room.rotation_y_degrees),scale:[1,1,1]},color:room.color,visible:true,semantic_role:'structure'});
 }
 for(const mark of parsed.landmarks){
  const geometry=mark.shape==='box'?{kind:'box' as const,width:mark.width_m,height:mark.height_m,depth:mark.depth_m}:mark.shape==='cylinder'?{kind:'cylinder' as const,radius:Math.max(mark.width_m,mark.depth_m)/2,height:mark.height_m}:{kind:'sphere' as const,radius:Math.max(mark.width_m,mark.height_m,mark.depth_m)/2};
  const centerY=mark.base_y_m+(mark.shape==='sphere'?Math.max(mark.width_m,mark.height_m,mark.depth_m)/2:mark.height_m/2);
  nodes.push({id:stableId(`${salt}:landmark:${mark.key}`),name:mark.label,entity_id:entity.id,entity_revision_id:entity.revision_id,parent_id:null,geometry,
   transform:{position:[mark.center_x_m,centerY,mark.center_z_m],quaternion:yaw(mark.rotation_y_degrees),scale:[1,1,1]},color:mark.color,visible:true,semantic_role:mark.role==='prop_placeholder'?'prop':mark.role==='landmark'?'landmark':'structure'});
 }
 const cam=parsed.hero_camera,position=new THREE.Vector3(cam.position_m.x,cam.position_m.y,cam.position_m.z),target=new THREE.Vector3(cam.look_at_m.x,cam.look_at_m.y,cam.look_at_m.z);
 const matrix=new THREE.Matrix4().lookAt(position,target,new THREE.Vector3(0,1,0)),quaternion=new THREE.Quaternion().setFromRotationMatrix(matrix).normalize();
 return SceneDraftSchema.parse({schema_version:'1.0',evaluator_version:SPATIAL_VERSION,nodes,background:parsed.ground_color,
  camera:{name:'Hero camera',position:[position.x,position.y,position.z],quaternion:[quaternion.x,quaternion.y,quaternion.z,quaternion.w],fov:cam.fov_degrees,near:0.1,far:2000,aspect:1536/1024}});
}
