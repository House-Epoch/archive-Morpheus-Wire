import {describe,it,expect} from 'vitest';
import sharp from 'sharp';
import {buildMeshyRequest,MESHY_PROFILE,downloadMeshyGlb} from './meshy-provider.js';
import {decodeGlb,encodeGlb,normalizeGlb} from './glb.js';
import {ModelPlanSchema} from '@morpheus-wire/contracts';

async function isolatedGlb(){
 // Binary validator fixture only: never stored in the app or represented as provider output.
 const png=await sharp({create:{width:4,height:4,channels:3,background:'#123456'}}).png().toBuffer();
 const positions=Buffer.from(new Float32Array([-1,2,0,1,2,1,0,4,0]).buffer),normals=Buffer.from(new Float32Array([0,0,1,0,0,1,0,0,1]).buffer),uv=Buffer.from(new Float32Array([0,0,1,0,0.5,1]).buffer);
 const binary=Buffer.concat([positions,normals,uv,png]);
 const json={asset:{version:'2.0'},scene:0,scenes:[{nodes:[0]}],nodes:[{mesh:0,translation:[3,5,2]}],
  buffers:[{byteLength:binary.length}],bufferViews:[{buffer:0,byteOffset:0,byteLength:36,target:34962},{buffer:0,byteOffset:36,byteLength:36,target:34962},{buffer:0,byteOffset:72,byteLength:24,target:34962},{buffer:0,byteOffset:96,byteLength:png.length}],
  accessors:[{bufferView:0,componentType:5126,count:3,type:'VEC3',min:[-1,2,0],max:[1,4,1]},{bufferView:1,componentType:5126,count:3,type:'VEC3'},{bufferView:2,componentType:5126,count:3,type:'VEC2'}],
  images:[{bufferView:3,mimeType:'image/png'}],textures:[{source:0}],materials:[{pbrMetallicRoughness:{baseColorTexture:{index:0},metallicFactor:0}}],meshes:[{primitives:[{attributes:{POSITION:0,NORMAL:1,TEXCOORD_0:2},material:0}]}]};
 return {json,binary,bytes:encodeGlb(json,binary)};
}
describe('Meshy exact model and retained GLB contract (no paid calls)',()=>{
 it('uses exactly one PNG source and the requested meshy-7 despite deprecation',()=>{
  const request=buildMeshyRequest('data:image/png;base64,YWJj','cast');
  expect(request.ai_model).toBe('meshy-7');expect(request.pose_mode).toBe('a-pose');expect(request.should_texture).toBe(true);expect(request).not.toHaveProperty('image_urls');
  expect(buildMeshyRequest('data:image/png;base64,YWJj','prop').pose_mode).toBe('');expect(MESHY_PROFILE.estimated_credits).toBe(30);
  expect(()=>buildMeshyRequest('https://unknown.example/image.png','cast')).toThrow('meshy_requires_single_clean_png');
  const input={reference_id:'00000000-0000-4000-8000-000000000001',expected_reference_revision_id:'00000000-0000-4000-8000-000000000002',height_meters:1.8,max_native_credits:30};
  expect(ModelPlanSchema.safeParse(input).success).toBe(true);expect(ModelPlanSchema.safeParse({...input,reference_ids:[input.reference_id]}).success).toBe(false);expect(ModelPlanSchema.safeParse({...input,height_meters:0}).success).toBe(false);
 });
 it('refuses arbitrary or insecure model-download hosts without network access',async()=>{
  await expect(downloadMeshyGlb('http://assets.meshy.ai/file.glb')).rejects.toThrow('meshy_asset_host_invalid');
  await expect(downloadMeshyGlb('https://example.com/file.glb')).rejects.toThrow('meshy_asset_host_invalid');
 });
 it('validates real GLB binary and decoded textures, then grounds and scales the retained mesh',async()=>{
  const source=await isolatedGlb(),result=await normalizeGlb(source.bytes,1.8);
  expect(result.bounds.min).toEqual([-0.9,0,-0.45]);expect(result.bounds.max).toEqual([0.9,1.8,0.45]);
  expect(result.textures).toHaveLength(1);expect(result.textures[0]?.width).toBe(4);expect(result.validation.triangles).toBe(1);expect(result.validation.pose_ready).toBe(false);expect(result.validation.motion_ready).toBe(false);
  expect(decodeGlb(result.bytes).json.nodes).toHaveLength(2);expect(decodeGlb(source.bytes).json.nodes).toHaveLength(1);
 });
 it('rejects external resources, texture-free material, corrupt buffer ranges, and false accessor bounds',async()=>{
  const fixture=await isolatedGlb();
  await expect(normalizeGlb(encodeGlb({...fixture.json,images:[{uri:'https://example.com/texture.png'}]},fixture.binary),1)).rejects.toThrow('glb_external_resources_forbidden');
  await expect(normalizeGlb(encodeGlb({...fixture.json,materials:[{}]},fixture.binary),1)).rejects.toThrow('model_material_texture_missing');
  const broken=structuredClone(fixture.json);broken.bufferViews[0]!.byteLength=4;
  await expect(normalizeGlb(encodeGlb(broken,fixture.binary),1)).rejects.toThrow('glb_validation_failed');
  const falseBounds=structuredClone(fixture.json);falseBounds.accessors[0]!.max=[999,999,999];
  await expect(normalizeGlb(encodeGlb(falseBounds,fixture.binary),1)).rejects.toThrow('glb_validation_failed');
 });
 it('rejects truncated headers and invalid model dimensions',async()=>{
  const fixture=await isolatedGlb();expect(()=>decodeGlb(fixture.bytes.subarray(0,-1))).toThrow('glb_header_invalid');
  await expect(normalizeGlb(fixture.bytes,0)).rejects.toThrow('model_bounds_invalid');
 });
});
