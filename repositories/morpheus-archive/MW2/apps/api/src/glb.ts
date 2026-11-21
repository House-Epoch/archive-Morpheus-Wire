import {validateBytes} from 'gltf-validator';
import {Matrix4,Quaternion,Vector3,Box3} from 'three';
import {ExecutionError} from './provider.js';
import {inspectStillImage} from './media-storage.js';
type Gltf={asset:{version:string;generator?:string};buffers?:{uri?:string;byteLength:number}[];bufferViews?:{buffer:number;byteOffset?:number;byteLength:number}[];images?:{uri?:string;bufferView?:number;mimeType?:string}[];textures?:{source?:number}[];materials?:{pbrMetallicRoughness?:{baseColorTexture?:{index:number}};extensions?:{KHR_materials_pbrSpecularGlossiness?:{diffuseTexture?:{index:number}}}}[];extensionsRequired?:string[];accessors?:{count:number;min?:number[];max?:number[]}[];meshes?:{primitives:{mode?:number;indices?:number;attributes:{POSITION?:number};material?:number}[]}[];nodes?:{mesh?:number;children?:number[];matrix?:number[];translation?:number[];rotation?:number[];scale?:number[];name?:string}[];scenes?:{nodes?:number[]}[];scene?:number;skins?:unknown[]};
export function decodeGlb(bytes:Buffer){
 if(bytes.length>50_000_000)throw new ExecutionError('model_size_limit');
 if(bytes.length<20||bytes.toString('ascii',0,4)!=='glTF'||bytes.readUInt32LE(4)!==2||bytes.readUInt32LE(8)!==bytes.length)throw new ExecutionError('glb_header_invalid');
 let json:Gltf|undefined,bin:Buffer|undefined;
 for(let offset=12;offset<bytes.length;){
  if(offset+8>bytes.length)throw new ExecutionError('glb_chunk_invalid');
  const length=bytes.readUInt32LE(offset),type=bytes.readUInt32LE(offset+4);offset+=8;
  if(length%4||offset+length>bytes.length)throw new ExecutionError('glb_chunk_invalid');
  if(type===0x4e4f534a){if(json||offset!==20)throw new ExecutionError('glb_json_invalid');try{json=JSON.parse(bytes.toString('utf8',offset,offset+length));}catch{throw new ExecutionError('glb_json_invalid');}}
  else if(type===0x004e4942){if(bin)throw new ExecutionError('glb_binary_invalid');bin=bytes.subarray(offset,offset+length);}
  else throw new ExecutionError('glb_chunk_unsupported');
  offset+=length;
 }
 if(!json||!bin||json.asset?.version!=='2.0')throw new ExecutionError('glb_content_invalid');
 return {json,bin};
}
export function encodeGlb(json:unknown,bin:Buffer){
 const encoded=Buffer.from(JSON.stringify(json),'utf8'),jsonPad=Buffer.alloc(Math.ceil(encoded.length/4)*4,32);encoded.copy(jsonPad);
 const binPad=Buffer.alloc(Math.ceil(bin.length/4)*4);bin.copy(binPad);
 const result=Buffer.alloc(12+8+jsonPad.length+8+binPad.length);result.write('glTF');result.writeUInt32LE(2,4);result.writeUInt32LE(result.length,8);result.writeUInt32LE(jsonPad.length,12);result.writeUInt32LE(0x4e4f534a,16);jsonPad.copy(result,20);const offset=20+jsonPad.length;result.writeUInt32LE(binPad.length,offset);result.writeUInt32LE(0x004e4942,offset+4);binPad.copy(result,offset+8);return result;
}
export async function normalizeGlb(bytes:Buffer,heightMeters:number){
 const {json,bin}=decodeGlb(bytes);
 if(json.buffers?.length!==1||json.buffers[0]?.uri||json.images?.some(image=>!!image.uri))throw new ExecutionError('glb_external_resources_forbidden');
 if(json.extensionsRequired?.some(extension=>!['KHR_materials_unlit','KHR_materials_pbrSpecularGlossiness','KHR_texture_transform'].includes(extension)))throw new ExecutionError('glb_required_extension_unsupported');
 const report=await validateBytes(bytes,{format:'glb',uri:'model.glb',maxIssues:100,writeTimestamp:false,externalResourceFunction:async()=>{throw new Error('External resources forbidden');}});
 if(report.issues.numErrors>0)throw new ExecutionError('glb_validation_failed');
 const nodes=json.nodes??[],meshes=json.meshes??[],accessors=json.accessors??[],roots=json.scenes?.[json.scene??0]?.nodes??[];
 if(nodes.length>5000||!roots.length||!meshes.length)throw new ExecutionError('glb_scene_invalid');
 const bounds=new Box3(),seen=new Set<number>();let triangles=0;
 function visit(index:number,parent:Matrix4){
  const node=nodes[index];if(!node||seen.has(index))throw new ExecutionError('glb_node_graph_invalid');seen.add(index);
  const local=node.matrix?new Matrix4().fromArray(node.matrix):new Matrix4().compose(new Vector3().fromArray(node.translation??[0,0,0]),new Quaternion().fromArray(node.rotation??[0,0,0,1]),new Vector3().fromArray(node.scale??[1,1,1]));
  const world=new Matrix4().multiplyMatrices(parent,local);
  if(node.mesh!==undefined){
   const mesh=meshes[node.mesh];if(!mesh)throw new ExecutionError('glb_mesh_missing');
   for(const primitive of mesh.primitives){
    const position=accessors[primitive.attributes.POSITION??-1];
    if((primitive.mode??4)!==4||!position?.min||!position.max)throw new ExecutionError('glb_mesh_unsupported');
    const material=json.materials?.[primitive.material??-1];
    const baseTexture=material?.pbrMetallicRoughness?.baseColorTexture??material?.extensions?.KHR_materials_pbrSpecularGlossiness?.diffuseTexture;
    if(baseTexture===undefined||json.textures?.[baseTexture.index]?.source===undefined)throw new ExecutionError('model_material_texture_missing');
    triangles+=(primitive.indices===undefined?position.count:accessors[primitive.indices]?.count??0)/3;
    if(triangles>300000)throw new ExecutionError('model_triangle_limit');
    bounds.union(new Box3(new Vector3().fromArray(position.min),new Vector3().fromArray(position.max)).applyMatrix4(world));
   }
  }
  for(const child of node.children??[])visit(child,world);
 }
 for(const root of roots)visit(root,new Matrix4());
 const size=bounds.getSize(new Vector3()),center=bounds.getCenter(new Vector3());
 if(!triangles||size.y<=0||![...size.toArray(),...center.toArray()].every(Number.isFinite)||!Number.isFinite(heightMeters)||heightMeters<=0||heightMeters>10000)throw new ExecutionError('model_bounds_invalid');
 const textures=[];
 for(const image of json.images??[]){
  const view=json.bufferViews?.[image.bufferView??-1];
  if(!view||view.buffer!==0)throw new ExecutionError('glb_texture_invalid');
  const texture=bin.subarray(view.byteOffset??0,(view.byteOffset??0)+view.byteLength);
  const inspected=await inspectStillImage(texture);textures.push({bytes:Buffer.from(texture),...inspected});
 }
 if(!textures.length||!json.materials?.length||!json.textures?.length)throw new ExecutionError('model_textures_missing');
 const scale=heightMeters/size.y,index=nodes.length;
 nodes.push({name:'MW2 metric normalization',children:roots,scale:[scale,scale,scale],translation:[-center.x*scale,-bounds.min.y*scale,-center.z*scale]});
 json.scenes![json.scene??0]!.nodes=[index];json.nodes=nodes;
 const normalized=encodeGlb(json,bin);
 if(normalized.length>50_000_000)throw new ExecutionError('model_size_limit');
 const normalizedReport=await validateBytes(normalized,{format:'glb',uri:'normalized.glb',maxIssues:100,writeTimestamp:false});
 if(normalizedReport.issues.numErrors)throw new ExecutionError('normalized_glb_invalid');
 return {bytes:normalized,textures,bounds:{min:[-size.x*scale/2,0,-size.z*scale/2],max:[size.x*scale/2,heightMeters,size.z*scale/2]},
  validation:{validator:report.validatorVersion,error_count:0,warnings:report.issues.messages.filter(message=>message.code).slice(0,20),triangles,texture_count:textures.length,original_bounds:{min:bounds.min.toArray(),max:bounds.max.toArray()},normalization:{scale,height_meters:heightMeters,units:'meters',up_axis:'+Y',forward_axis:'glTF +Z convention; visual orientation review required'},has_skin:(json.skins?.length??0)>0,static_mesh:true,texture_complete:true,pose_ready:false,motion_ready:false}};
}
