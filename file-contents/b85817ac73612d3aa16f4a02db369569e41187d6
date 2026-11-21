import test from 'node:test';
import assert from 'node:assert/strict';
import {projectNameKey,projectPicker} from '../../service/sdk/project-picker.mjs';

function fixture(projects=[],sources=[]){
  const reads=[];
  const store={list:async(table,where,options={})=>{
    reads.push({table,where,options});
    if(table==='sa_projects')return projects.filter(p=>p.owner_id===where.owner_id);
    if(table==='sa_sources'){
      assert.deepEqual(options.columns,['project_id','file_name']);
      return sources.filter(s=>where.project_id.includes(s.project_id)).map(({project_id,file_name})=>({project_id,file_name}));
    }
    throw new Error('Unexpected table');
  },insert:()=>{throw new Error('Picker must not write');},update:()=>{throw new Error('Picker must not select');}};
  return {store,reads};
}
test('empty and single-project libraries remain unselected without creating or opening anything',async()=>{
  for(const projects of [[],[{id:'project_one',name:'One',owner_id:'owner'}]]){
    const x=fixture(projects),result=await projectPicker(x.store,'owner');
    assert.equal(result.project_id,null);assert.equal(result.selection_required,true);
    assert.equal(result.projects.length,projects.length);assert.deepEqual(result.recommendations,[]);
    assert.equal(x.reads.length,1);
  }
});
test('the actual InterKnotted attachment matches punctuation, camel case, episode words and repeated copy suffixes',async()=>{
  const filename='InterKnotted_Episode_1_The_Last_Fall(1)(1).docx';
  assert.equal(projectNameKey(filename,{filename:true}),projectNameKey('Inter/Knotted Episode One: The Last Fall'));
  const x=fixture([{id:'project_inter_knotted_episode_one_the_last_fall',name:'Inter/Knotted Episode One: The Last Fall',owner_id:'owner'}]);
  const result=await projectPicker(x.store,'owner',{source_name:filename});
  assert.deepEqual(result.recommendations.map(p=>p.project_id),['project_inter_knotted_episode_one_the_last_fall']);
  assert.equal(result.project_id,null);assert.equal(result.selection_required,true);
});
test('source filename matching reads only owned metadata and never returns source text',async()=>{
  const x=fixture([{id:'project_mine',name:'Working title',owner_id:'owner'},{id:'project_private',name:'Draft',owner_id:'other'}],
    [{project_id:'project_mine',file_name:'The_Lantern_Final.docx',text:'PRIVATE STORY BODY'},{project_id:'project_private',file_name:'The_Lantern_Final.docx'}]);
  const result=await projectPicker(x.store,'owner',{source_name:'/workspace/The_Lantern_Final(2).docx'});
  assert.deepEqual(result.projects.map(p=>p.project_id),['project_mine']);
  assert.deepEqual(result.recommendations,[{project_id:'project_mine',name:'Working title',reason:'source_filename_match'}]);
  assert.deepEqual(x.reads[1].where,{project_id:['project_mine']});
  assert.ok(!JSON.stringify(result).includes('PRIVATE STORY BODY'));
});
test('ambiguous matches remain suggestions and different episodes never match',async()=>{
  const x=fixture([{id:'project_a',name:'A Story Episode One',owner_id:'owner'},{id:'project_b',name:'A Story Episode 1',owner_id:'owner'}]);
  const matched=await projectPicker(x.store,'owner',{query:'A Story Episode 1'});
  assert.equal(matched.recommendations.length,2);assert.equal(matched.project_id,null);
  assert.deepEqual((await projectPicker(x.store,'owner',{source_name:'A_Story_Episode_2.docx'})).recommendations,[]);
});
test('source lookups are bounded to batches of owned project ids',async()=>{
  const x=fixture(Array.from({length:205},(_,i)=>({id:'project_'+i,name:'Story '+i,owner_id:'owner'})));
  await projectPicker(x.store,'owner',{source_name:'Not_A_Match.docx'});
  assert.deepEqual(x.reads.filter(r=>r.table==='sa_sources').map(r=>r.where.project_id.length),[100,100,5]);
});
