import {describe,expect,it} from 'vitest';
import {compileLocationRecipe,validateLocationRecipe,LocationRecipeSchema,type LocationRecipe} from './location-recipe.js';
import {evaluateScene,disposeScene} from './evaluator.js';
// Isolated unit recipe. Not application data.
const recipe:LocationRecipe={summary:'A small greenhouse with a north door and broken south panes.',
 rooms:[{key:'greenhouse',label:'Greenhouse',width_m:8,depth_m:6,height_m:3.2,center_x_m:0,center_z_m:0,floor_y_m:0,rotation_y_degrees:0,floor:true,ceiling:false,color:'#8995a4',openings:[{key:'north_door',label:'North door',wall:'north',offset_m:3.5,bottom_m:0,width_m:1,height_m:2.1,kind:'door'},{key:'south_panes',label:'Broken south panes',wall:'south',offset_m:1,bottom_m:1,width_m:6,height_m:1.5,kind:'window'}]}],
 landmarks:[{key:'orange_tree',label:'Central orange tree',shape:'cylinder',width_m:1.6,height_m:2.6,depth_m:1.6,center_x_m:0,center_z_m:0,base_y_m:0,rotation_y_degrees:0,color:'#6b7a4f',role:'landmark',placeholder_for_entity_key:''},{key:'tin_box',label:'Tin box (placeholder)',shape:'box',width_m:0.3,height_m:0.15,depth_m:0.2,center_x_m:0.6,center_z_m:0.4,base_y_m:0,rotation_y_degrees:20,color:'#9c8f6c',role:'prop_placeholder',placeholder_for_entity_key:'tin_box'}],
 hero_camera:{position_m:{x:0,y:1.7,z:-6.5},look_at_m:{x:0,y:1.2,z:0},fov_degrees:45,rationale:'From the north door looking down the length of the greenhouse.'},ground_color:'#151923',open_questions:['Roof glazing shape is not described.']};
describe('location recipe',()=>{
 it('uses only structured-output compatible schema shapes (no tuples, no optional fields)',()=>{
  const walk=(schema:any,path:string[]=[]):string[]=>{
   const def=schema?._def;if(!def)return [];const type=def.typeName;
   if(type==='ZodTuple')return [`${path.join('.')}: tuple`];
   if(type==='ZodOptional'||type==='ZodDefault')return [`${path.join('.')}: ${type}`];
   if(type==='ZodObject')return Object.entries(schema.shape).flatMap(([k,v])=>walk(v,[...path,k]));
   if(type==='ZodArray')return walk(def.type,[...path,'[]']);
   if(type==='ZodEffects')return walk(def.schema,path);
   return [];
  };
  expect(walk(LocationRecipeSchema)).toEqual([]);
 });
 it('compiles deterministically into a validated blockout pinned to the location identity',()=>{
  const entity={id:'11111111-1111-4111-8111-111111111111',revision_id:'22222222-2222-4222-8222-222222222222'};
  const first=compileLocationRecipe(recipe,entity,'salt'),second=compileLocationRecipe(recipe,entity,'salt');
  expect(JSON.stringify(first)).toBe(JSON.stringify(second));
  expect(first.nodes).toHaveLength(3);expect(first.nodes.every(n=>n.entity_id===entity.id&&n.entity_revision_id===entity.revision_id)).toBe(true);
  const room=first.nodes.find(n=>n.geometry.kind==='room')!;expect(room.geometry.kind==='room'&&room.geometry.openings).toHaveLength(2);
  const tree=first.nodes.find(n=>n.name==='Central orange tree')!;expect(tree.transform.position[1]).toBeCloseTo(1.3);expect(tree.semantic_role).toBe('landmark');
  expect(first.nodes.find(n=>n.name.startsWith('Tin box'))!.semantic_role).toBe('prop');
  expect(first.camera.name).toBe('Hero camera');expect(first.camera.fov).toBe(45);
  const evaluated=evaluateScene(first);expect(evaluated.bounds).toHaveLength(3);disposeScene(evaluated.root);
  expect(compileLocationRecipe(recipe,entity,'other').nodes[0]!.id).not.toBe(first.nodes[0]!.id);
 });
 it('rejects impossible rooms, overlapping openings and a degenerate hero camera',()=>{
  expect(validateLocationRecipe(recipe)).toEqual([]);
  expect(validateLocationRecipe({...recipe,rooms:[{...recipe.rooms[0]!,width_m:0.3}]})).toContain('room_too_small_for_walls');
  expect(validateLocationRecipe({...recipe,rooms:[{...recipe.rooms[0]!,openings:[recipe.rooms[0]!.openings[0]!,{...recipe.rooms[0]!.openings[0]!,key:'again'}]}]})).toContain('openings_overlap');
  expect(validateLocationRecipe({...recipe,rooms:[{...recipe.rooms[0]!,openings:[{...recipe.rooms[0]!.openings[0]!,offset_m:7.8}]}]})).toContain('opening_outside_wall');
  expect(validateLocationRecipe({...recipe,hero_camera:{...recipe.hero_camera,look_at_m:recipe.hero_camera.position_m}})).toContain('hero_camera_degenerate');
  expect(validateLocationRecipe({...recipe,rooms:[],landmarks:[]})).toContain('recipe_requires_geometry');
  expect(()=>compileLocationRecipe({...recipe,rooms:[],landmarks:[]},{id:'11111111-1111-4111-8111-111111111111',revision_id:'22222222-2222-4222-8222-222222222222'},'s')).toThrow('recipe_requires_geometry');
 });
});
