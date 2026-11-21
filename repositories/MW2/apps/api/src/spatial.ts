import { createHash, randomUUID } from 'node:crypto';
import { createClient } from '@supabase/supabase-js';
import type { FastifyInstance } from 'fastify';
import type postgres from 'postgres';
import { z } from 'zod';
import { CaptureMomentSchema, SaveSceneSchema, SaveStoryboardSchema, SceneDraftSchema, StoryboardSchema, resolveStoryboard, evaluateScene, disposeScene, resolvePoseIntents, solveMotionConstraints, solveLookAt, attachToSocket, observeMeshyMotion, promotePlaceholder, extendConnectiveSpace, PoseIntentSchema, MotionConstraintSchema, ConnectiveSpaceSchema, MeshyMotionTrackSchema, type SceneDraft } from '@morpheus-wire/spatial';
import { meshyTextToMotionAdapter } from './meshy-provider.js';
import { DomainError, type ApiContext } from './core.js';
import { inspectStillImage,signedArtifactUrl } from './media-storage.js';
import { authorizedRigProfiles } from './spatial-rigs.js';

const bucket='mw2-captures';
const json=(value:unknown)=>value as postgres.JSONValue;
const params=(value:unknown)=>z.object({id:z.string().uuid()}).parse(value).id;
const hash=(value:string|Buffer)=>createHash('sha256').update(value).digest('hex');
export function inspectCapturePng(data:string){
  if(!/^data:image\/png;base64,[A-Za-z0-9+/]+={0,2}$/.test(data))throw new DomainError(422,'capture_requires_png');
  const bytes=Buffer.from(data.slice('data:image/png;base64,'.length),'base64');
  if(bytes.length>5_000_000||bytes.length<45||!bytes.subarray(0,8).equals(Buffer.from([137,80,78,71,13,10,26,10]))||bytes.toString('ascii',12,16)!=='IHDR')throw new DomainError(422,'capture_png_invalid');
  const width=bytes.readUInt32BE(16),height=bytes.readUInt32BE(20);
  if(width<64||height<64||width>4096||height>4096)throw new DomainError(422,'capture_dimensions_invalid');
  if(bytes.toString('ascii',bytes.length-8,bytes.length-4)!=='IEND')throw new DomainError(422,'capture_png_incomplete');
  return {bytes,width,height,content_hash:hash(bytes)};
}
export function registerSpatialRoutes(app:FastifyInstance,context:ApiContext){
  const {db,actor,account,mutate}=context;
  const storageKey=process.env.SUPABASE_SERVICE_ROLE_KEY??process.env.SUPABASE_SECRET_KEY;
  const storage=process.env.SUPABASE_URL&&storageKey?createClient(process.env.SUPABASE_URL,storageKey,{auth:{persistSession:false,autoRefreshToken:false}}).storage:null;
  async function production(sql:postgres.Sql|postgres.TransactionSql,productionId:string,accountId:string,write=false){
    const [p]=await sql`select p.id,p.project_id,p.output_mode from public.productions p join public.projects story on story.id=p.project_id and story.account_id=p.account_id where p.id=${productionId} and p.account_id=${accountId} and story.status in ${sql(write?['active']:['active','archived'])}`;
    if(!p)throw new DomainError(404,'production_not_found');return p;
  }
  async function retainRevision(tx:postgres.TransactionSql,record:Record<string,any>,type:'Scene'|'Storyboard'){
    await tx`insert into mw2_private.staging_revisions(revision_id,account_id,project_id,production_id,record_type,record_id,content) values(${record.revision_id},${record.account_id},${record.project_id},${record.production_id},${type},${record.id},${tx.json(json(record.state))})`;
  }
  app.get('/productions/:id/staging',async req=>{
    const productionId=params(req.params),a=await account(actor(req));await production(db,productionId,a.id);
    const [[scene],[storyboard],moments,[g3]]=await Promise.all([
      db`select * from public.staging_scenes where production_id=${productionId} and account_id=${a.id}`,
      db`select * from public.storyboards where production_id=${productionId} and account_id=${a.id}`,
      db`select * from public.moments where production_id=${productionId} and account_id=${a.id} order by created_at desc limit 1000`,
      db`select id,storyboard_revision_id,manifest_hash,created_at from public.storyboard_approvals where production_id=${productionId} and account_id=${a.id} order by created_at desc limit 1`,
    ]);
    const withImages=await Promise.all(moments.map(async moment=>{
      const {capture_storage_path,...visible}=moment;
      if(!storage)return {...visible,capture_url:null};
      const signed=await storage.from(bucket).createSignedUrl(capture_storage_path,600);
      return {...visible,capture_url:signed.data?.signedUrl??null};
    }));
    return {scene:scene??null,storyboard:storyboard??null,moments:withImages,capture_available:!!storage,g3_approval:g3??null,readiness:{static_storyboard:!!storyboard?.state.entries.length,scene_available:!!scene,moment_count:withImages.length,g3_pinned:!!g3&&g3.storyboard_revision_id===storyboard?.revision_id}};
  });
  app.put('/productions/:id/scene',async req=>{
    const productionId=params(req.params),input=SaveSceneSchema.parse(req.body);
    return mutate(actor(req),req.id,'scene.save',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const p=await production(tx,productionId,a,true);
      const entityNodes=input.scene.nodes.filter(n=>n.entity_id);
      if(entityNodes.length){
        const ids=[...new Set(entityNodes.map(n=>n.entity_id!))];const entities=await tx`select id,revision_id from entities where account_id=${a} and project_id=${p.project_id} and id in ${tx(ids)}`;
        for(const node of entityNodes)if(!entities.some(e=>e.id===node.entity_id&&e.revision_id===node.entity_revision_id))throw new DomainError(409,'scene_entity_revision_unavailable');
      }
      const modelNodes=input.scene.nodes.filter(n=>n.geometry.kind==='model');
      for(const node of modelNodes){
        if(node.geometry.kind!=='model')continue;const geometry=node.geometry;
        const [representation]=await tx`select id from representations where account_id=${a} and project_id=${p.project_id} and id=${geometry.representation_id} and revision_id=${geometry.representation_revision_id} and artifact_id=${geometry.artifact_id} and artifact_revision_id=${geometry.artifact_revision_id} and entity_id=${node.entity_id} and entity_revision_id=${node.entity_revision_id} and readiness->>'mesh_valid'='true' and readiness->>'static_inspection'='true'`;
        if(!representation)throw new DomainError(409,'model_representation_revision_unavailable');
      }
      await authorizedRigProfiles(tx,a,p.project_id,input.scene);
      const evaluated=modelNodes.length?null:evaluateScene(input.scene);if(evaluated)disposeScene(evaluated.root);
      const [prior]=await tx`select id,revision_id from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
      if((prior?.revision_id??null)!==input.expected_revision_id)throw new DomainError(409,'scene_revision_conflict');
      const revision=randomUUID();
      const [scene]=prior?await tx`update staging_scenes set state=${tx.json(json(input.scene))},revision_id=${revision},updated_at=now() where id=${prior.id} returning *`:await tx`insert into staging_scenes(account_id,project_id,production_id,revision_id,state) values(${a},${p.project_id},${productionId},${revision},${tx.json(json(input.scene))}) returning *`;
      await retainRevision(tx,scene!,'Scene');return {targetId:scene!.id,result:{scene,bounds:evaluated?.bounds??null}};
    });
  });
  app.put('/productions/:id/storyboard',async req=>{
    const productionId=params(req.params),input=SaveStoryboardSchema.parse(req.body);
    return mutate(actor(req),req.id,'storyboard.save',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const p=await production(tx,productionId,a,true);
      const [prior]=await tx`select id,revision_id from storyboards where production_id=${productionId} and account_id=${a} for update`;
      if((prior?.revision_id??null)!==input.expected_revision_id)throw new DomainError(409,'storyboard_revision_conflict');
      if(input.storyboard.entries.length){
        const revisions=input.storyboard.entries.map(e=>e.moment_revision_id);const moments=await tx`select id,revision_id from moments where account_id=${a} and production_id=${productionId} and revision_id in ${tx(revisions)}`;
        for(const entry of input.storyboard.entries)if(!moments.some(m=>m.id===entry.moment_id&&m.revision_id===entry.moment_revision_id))throw new DomainError(409,'moment_revision_unavailable');
      }
      if(input.storyboard.cues.length){
        const ids=input.storyboard.cues.map(c=>c.dialogue_id);const lines=await tx`select id,revision_id from dialogues where candidate=false and account_id=${a} and project_id=${p.project_id} and id in ${tx(ids)}`;
        for(const cue of input.storyboard.cues)if(!lines.some(d=>d.id===cue.dialogue_id&&d.revision_id===cue.dialogue_revision_id))throw new DomainError(409,'dialogue_revision_unavailable');
      }
      const [storyboard]=prior?await tx`update storyboards set state=${tx.json(json(input.storyboard))},revision_id=gen_random_uuid(),updated_at=now() where id=${prior.id} returning *`:await tx`insert into storyboards(account_id,project_id,production_id,state) values(${a},${p.project_id},${productionId},${tx.json(json(input.storyboard))}) returning *`;
      await retainRevision(tx,storyboard!,'Storyboard');return {targetId:storyboard!.id,result:{storyboard,timing:resolveStoryboard(input.storyboard)}};
    });
  });
  app.post('/productions/:id/storyboard/approve',async req=>{
    const productionId=params(req.params),input=z.object({expected_revision_id:z.string().uuid()}).strict().parse(req.body);
    return mutate(actor(req),req.id,'output.approve_static_timeline',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const p=await production(tx,productionId,a,true);
      const [board]=await tx`select * from storyboards where production_id=${productionId} and account_id=${a} for update`;
      if(!board||board.revision_id!==input.expected_revision_id)throw new DomainError(409,'storyboard_revision_conflict');
      const parsed=StoryboardSchema.parse(board.state);
      if(!parsed.entries.length)throw new DomainError(422,'storyboard_empty');
      const manifestHash=hash(JSON.stringify(parsed));
      const [approval]=await tx`insert into public.storyboard_approvals(account_id,project_id,production_id,storyboard_id,storyboard_revision_id,manifest_hash,actor_user_id) values(${a},${p.project_id},${productionId},${board.id},${board.revision_id},${manifestHash},${actor(req)}) returning *`;
      return {targetId:board.id,result:{approval}};
    });
  });
  app.post('/productions/:id/moments',async req=>{
    const productionId=params(req.params),input=CaptureMomentSchema.parse(req.body),capture=inspectCapturePng(input.capture_png);
    await inspectStillImage(capture.bytes);
    if(Math.abs(capture.width/capture.height-input.scene.camera.aspect)>0.01)throw new DomainError(422,'capture_camera_aspect_mismatch');
    if(!storage)throw new DomainError(409,'capture_storage_not_configured');
    const {capture_png,...plan}=input;
    return mutate(actor(req),req.id,'moment.capture',req.headers['idempotency-key'],{productionId,...plan,capture_hash:capture.content_hash},async(tx,a)=>{
      const p=await production(tx,productionId,a,true);
      const [scene]=await tx`select revision_id,state from staging_scenes where account_id=${a} and production_id=${productionId} for update`;
      if(!scene||scene.revision_id!==input.expected_scene_revision_id||JSON.stringify(SceneDraftSchema.parse(scene.state))!==JSON.stringify(input.scene))throw new DomainError(409,'capture_scene_changed');
      await authorizedRigProfiles(tx,a,p.project_id,input.scene);
      if(input.event_id){const [event]=await tx`select id from events where id=${input.event_id} and account_id=${a} and project_id=${p.project_id}`;if(!event)throw new DomainError(409,'event_unavailable');}
      const [board]=await tx`select * from storyboards where account_id=${a} and production_id=${productionId} for update`;
      const state=StoryboardSchema.parse(board?.state??{entries:[],cues:[]});
      const origin=state.entries.find(e=>e.id===input.origin_entry_id);
      if(input.origin_entry_id&&(!origin||board?.revision_id!==input.expected_storyboard_revision_id))throw new DomainError(409,'origin_entry_changed');
      if(input.moment_id&&(!origin||origin.moment_id!==input.moment_id))throw new DomainError(409,'moment_save_requires_origin_entry');
      const momentId=input.moment_id??randomUUID(),revision=randomUUID();
      const path=`accounts/${a}/artifacts/${momentId}/revisions/${revision}/capture/${capture.content_hash}.png`;
      const existingBucket=await storage.getBucket(bucket);
      if(existingBucket.error){const created=await storage.createBucket(bucket,{public:false,fileSizeLimit:5_000_000,allowedMimeTypes:['image/png']});if(created.error&&created.error.message!=='The resource already exists')throw new DomainError(503,'capture_storage_unavailable');}
      else if(existingBucket.data.public)throw new DomainError(503,'capture_bucket_must_be_private');
      const upload=await storage.from(bucket).upload(path,capture.bytes,{contentType:'image/png',upsert:false});
      if(upload.error)throw new DomainError(503,'capture_upload_failed');
      try{
        const [moment]=await tx`insert into moments(id,revision_id,account_id,project_id,production_id,name,event_id,scene_revision_id,scene_state,capture_storage_path,capture_hash,capture_width,capture_height,lineage_moment_id) values(${momentId},${revision},${a},${p.project_id},${productionId},${input.name},${input.event_id},${scene.revision_id},${tx.json(json(input.scene))},${path},${capture.content_hash},${capture.width},${capture.height},${origin?.moment_id??null}) returning *`;
        let storyboard=null;
        if(input.moment_id&&origin){
          origin.moment_revision_id=revision;
          [storyboard]=await tx`update storyboards set state=${tx.json(json(state))},revision_id=gen_random_uuid(),updated_at=now() where id=${board!.id} returning *`;
          await retainRevision(tx,storyboard!,'Storyboard');
        }
        return {targetId:momentId,result:{moment,storyboard}};
      }catch(error){await storage.from(bucket).remove([path]);throw error;}
    });
  });
  app.get('/productions/:id/model-catalog',async req=>{
    const productionId=params(req.params),a=await account(actor(req)),p=await production(db,productionId,a.id);
    const representations=await db`select r.*,e.display_name from representations r join entities e on e.id=r.entity_id and e.account_id=r.account_id and e.project_id=r.project_id where r.account_id=${a.id} and r.project_id=${p.project_id} order by r.created_at desc limit 100`;
    return {representations,rig_profiles:representations.length?await db`select * from rig_profiles where account_id=${a.id} and project_id=${p.project_id} order by created_at desc limit 200`:[]};
  });
  app.get('/productions/:id/rig-profiles/:rigId',async req=>{
    const {id:productionId,rigId}=z.object({id:z.string().uuid(),rigId:z.string().uuid()}).parse(req.params),{revision_id}=z.object({revision_id:z.string().uuid()}).parse(req.query),a=await account(actor(req)),p=await production(db,productionId,a.id);
    const [profile]=await db`select * from rig_profiles where account_id=${a.id} and project_id=${p.project_id} and id=${rigId} and revision_id=${revision_id}`;if(!profile)throw new DomainError(404,'reviewed_rig_profile_unavailable');return {profile};
  });
  async function persistScene(tx:postgres.TransactionSql,a:string,productionId:string,expected:string|null,scene:SceneDraft){
    const p=await production(tx,productionId,a,true);
    const entityNodes=scene.nodes.filter(n=>n.entity_id);
    if(entityNodes.length){
      const ids=[...new Set(entityNodes.map(n=>n.entity_id!))];const entities=await tx`select id,revision_id from entities where account_id=${a} and project_id=${p.project_id} and id in ${tx(ids)}`;
      for(const node of entityNodes)if(!entities.some(e=>e.id===node.entity_id&&e.revision_id===node.entity_revision_id))throw new DomainError(409,'scene_entity_revision_unavailable');
    }
    const modelNodes=scene.nodes.filter(n=>n.geometry.kind==='model');
    for(const node of modelNodes){
      if(node.geometry.kind!=='model')continue;const geometry=node.geometry;
      const [representation]=await tx`select id from representations where account_id=${a} and project_id=${p.project_id} and id=${geometry.representation_id} and revision_id=${geometry.representation_revision_id} and artifact_id=${geometry.artifact_id} and artifact_revision_id=${geometry.artifact_revision_id} and entity_id=${node.entity_id} and entity_revision_id=${node.entity_revision_id} and readiness->>'mesh_valid'='true' and readiness->>'static_inspection'='true'`;
      if(!representation)throw new DomainError(409,'model_representation_revision_unavailable');
    }
    await authorizedRigProfiles(tx,a,p.project_id,scene);
    const evaluated=modelNodes.length?null:evaluateScene(scene);if(evaluated)disposeScene(evaluated.root);
    const [prior]=await tx`select id,revision_id from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
    if((prior?.revision_id??null)!==expected)throw new DomainError(409,'scene_revision_conflict');
    const revision=randomUUID();
    const [row]=prior?await tx`update staging_scenes set state=${tx.json(json(scene))},revision_id=${revision},updated_at=now() where id=${prior.id} returning *`:await tx`insert into staging_scenes(account_id,project_id,production_id,revision_id,state) values(${a},${p.project_id},${productionId},${revision},${tx.json(json(scene))}) returning *`;
    await retainRevision(tx,row!,'Scene');return {scene:row!,bounds:evaluated?.bounds??null};
  }
  app.get('/productions/:id/model-artifacts/:artifactId',async req=>{
    const {id:productionId,artifactId}=z.object({id:z.string().uuid(),artifactId:z.string().uuid()}).parse(req.params);const {revision_id}=z.object({revision_id:z.string().uuid()}).parse(req.query);
    const a=await account(actor(req)),p=await production(db,productionId,a.id);
    const [artifact]=await db`select m.storage_path,m.content_hash from media_artifacts m join representations r on r.artifact_id=m.id and r.artifact_revision_id=m.revision_id and r.account_id=m.account_id where m.id=${artifactId} and m.revision_id=${revision_id} and m.account_id=${a.id} and r.project_id=${p.project_id}`;
    if(!artifact)throw new DomainError(404,'model_artifact_unavailable');return {url:await signedArtifactUrl(artifact.storage_path),content_hash:artifact.content_hash};
  });
  const SceneOpSchema=z.object({expected_revision_id:z.string().uuid().nullable()}).strict();
  app.post('/productions/:id/scene/pose',async req=>{
    const productionId=params(req.params),input=SceneOpSchema.extend({intents:z.array(PoseIntentSchema).min(1).max(40)}).parse(req.body);
    return mutate(actor(req),req.id,'scene.pose.resolve',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const [prior]=await tx`select revision_id,state from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
      if(!prior||prior.revision_id!==input.expected_revision_id)throw new DomainError(409,'scene_revision_conflict');
      const scene=resolvePoseIntents(SceneDraftSchema.parse(prior.state),input.intents);
      return {targetId:productionId,result:await persistScene(tx,a,productionId,input.expected_revision_id,scene)};
    });
  });
  app.post('/productions/:id/scene/constraints',async req=>{
    const productionId=params(req.params),input=SceneOpSchema.extend({constraints:z.array(MotionConstraintSchema).min(1).max(80)}).parse(req.body);
    return mutate(actor(req),req.id,'scene.constraint.solve',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const [prior]=await tx`select revision_id,state from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
      if(!prior||prior.revision_id!==input.expected_revision_id)throw new DomainError(409,'scene_revision_conflict');
      const scene=solveMotionConstraints(SceneDraftSchema.parse(prior.state),input.constraints);
      return {targetId:productionId,result:await persistScene(tx,a,productionId,input.expected_revision_id,scene)};
    });
  });
  app.post('/productions/:id/scene/look-at',async req=>{
    const productionId=params(req.params),input=SceneOpSchema.extend({instance_id:z.string().uuid(),target_id:z.string().uuid()}).parse(req.body);
    return mutate(actor(req),req.id,'scene.look_at.solve',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const [prior]=await tx`select revision_id,state from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
      if(!prior||prior.revision_id!==input.expected_revision_id)throw new DomainError(409,'scene_revision_conflict');
      const scene=structuredClone(SceneDraftSchema.parse(prior.state));
      const from=scene.nodes.find(n=>n.id===input.instance_id),to=scene.nodes.find(n=>n.id===input.target_id);
      if(!from||!to)throw new DomainError(404,'motion_instance_missing');
      from.transform.quaternion=solveLookAt(from,to);
      return {targetId:productionId,result:await persistScene(tx,a,productionId,input.expected_revision_id,scene)};
    });
  });
  app.post('/productions/:id/scene/sockets/attach',async req=>{
    const productionId=params(req.params),input=SceneOpSchema.extend({child_id:z.string().uuid(),parent_id:z.string().uuid(),parent_socket:z.string().min(1).max(64),child_socket:z.string().min(1).max(64).default('grip')}).parse(req.body);
    return mutate(actor(req),req.id,'scene.socket.attach',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const [prior]=await tx`select revision_id,state from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
      if(!prior||prior.revision_id!==input.expected_revision_id)throw new DomainError(409,'scene_revision_conflict');
      const scene=attachToSocket(SceneDraftSchema.parse(prior.state),input.child_id,input.parent_id,input.parent_socket,input.child_socket);
      return {targetId:productionId,result:await persistScene(tx,a,productionId,input.expected_revision_id,scene)};
    });
  });
  app.post('/productions/:id/scene/placeholders/promote',async req=>{
    const productionId=params(req.params),input=SceneOpSchema.extend({placeholder_id:z.string().uuid(),representation_id:z.string().uuid(),name:z.string().min(1).max(120).optional()}).parse(req.body);
    return mutate(actor(req),req.id,'scene.placeholder.promote',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const p=await production(tx,productionId,a,true);
      const [prior]=await tx`select revision_id,state from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
      if(!prior||prior.revision_id!==input.expected_revision_id)throw new DomainError(409,'scene_revision_conflict');
      const [rep]=await tx`select * from representations where account_id=${a} and project_id=${p.project_id} and id=${input.representation_id} and readiness->>'mesh_valid'='true' and readiness->>'static_inspection'='true'`;
      if(!rep)throw new DomainError(409,'model_representation_revision_unavailable');
      const scene=promotePlaceholder(SceneDraftSchema.parse(prior.state),input.placeholder_id,{kind:'model',representation_id:rep.id,representation_revision_id:rep.revision_id,artifact_id:rep.artifact_id,artifact_revision_id:rep.artifact_revision_id},input.name);
      const node=scene.nodes.find(n=>n.id===input.placeholder_id)!;
      node.entity_id=rep.entity_id;node.entity_revision_id=rep.entity_revision_id;
      return {targetId:productionId,result:await persistScene(tx,a,productionId,input.expected_revision_id,scene)};
    });
  });
  app.post('/productions/:id/scene/connective',async req=>{
    const productionId=params(req.params),input=SceneOpSchema.extend({space:ConnectiveSpaceSchema}).parse(req.body);
    return mutate(actor(req),req.id,'scene.connective.extend',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const [prior]=await tx`select revision_id,state from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
      if(!prior||prior.revision_id!==input.expected_revision_id)throw new DomainError(409,'scene_revision_conflict');
      const scene=extendConnectiveSpace(SceneDraftSchema.parse(prior.state),input.space);
      return {targetId:productionId,result:await persistScene(tx,a,productionId,input.expected_revision_id,scene)};
    });
  });
  app.post('/productions/:id/scene/meshy-motion',async req=>{
    const productionId=params(req.params),input=SceneOpSchema.extend({track:MeshyMotionTrackSchema.optional(),prompt:z.string().trim().min(1).max(400).optional(),instance_id:z.string().uuid(),constraints:z.array(MotionConstraintSchema).max(40).default([])}).parse(req.body);
    return mutate(actor(req),req.id,'motion.meshy.observe',req.headers['idempotency-key'],{productionId,...input},async(tx,a)=>{
      const adapter=meshyTextToMotionAdapter(input.prompt??input.track?.prompt??'observe');
      const [prior]=await tx`select revision_id,state from staging_scenes where production_id=${productionId} and account_id=${a} for update`;
      if(!prior||prior.revision_id!==input.expected_revision_id)throw new DomainError(409,'scene_revision_conflict');
      const draft=SceneDraftSchema.parse(prior.state);
      const node=draft.nodes.find(n=>n.id===input.instance_id);if(!node)throw new DomainError(404,'motion_instance_missing');
      const track=input.track??{id:randomUUID(),instance_id:input.instance_id,source:'meshy_text_to_motion' as const,prompt:input.prompt??'local observe',keys:[{tick:0,position:node.transform.position,quaternion:node.transform.quaternion},{tick:24000,position:[node.transform.position[0],node.transform.position[1],node.transform.position[2]+0.5] as [number,number,number],quaternion:node.transform.quaternion}]};
      const scene=observeMeshyMotion(draft,track,input.constraints);
      const saved=await persistScene(tx,a,productionId,input.expected_revision_id,scene);
      return {targetId:productionId,result:{...saved,meshy:adapter,paid_dispatch:false}};
    });
  });
}
