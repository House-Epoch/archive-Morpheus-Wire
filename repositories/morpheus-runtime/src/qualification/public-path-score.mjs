const applied=row=>['applied','prepared','unchanged'].includes(row.outcome);

/** Mechanical qualification receipt scorer. It does not judge or block story meaning. */
export function scorePublicTimingPath({trace,profile,sourceId,tpId,allowFixtureEdit=true}){
 const after=(index,predicate)=>trace.findIndex((row,i)=>i>index&&applied(row)&&predicate(row));
 const expectedContract='story.time_point/1';
 let best={completePath:false,missingSteps:['compatible_pinned_task'],matchingSkillId:null};
 for(let d=0;d<trace.length;d++){
  const discovery=trace[d];if(!applied(discovery)||discovery.operation!=='skills.discover'||discovery.participationMode!==profile)continue;
  for(const candidate of discovery.discoveredSkills ?? []){
   const taskIndex=after(d,row=>row.operation==='skills.read'&&row.layer==='task'&&row.skillId===candidate.skillId
    &&row.version===candidate.version&&row.releaseDigest===candidate.releaseDigest&&row.participationMode===profile
    &&row.compatibleContracts?.includes(expectedContract)&&row.publicOperations?.includes('story.patchTimePoint'));
   if(taskIndex<0)continue;
   const task=trace[taskIndex];
   const fragmentIndex=after(taskIndex,row=>row.operation==='skills.read'&&row.layer==='contract'&&row.skillId===task.skillId
    &&row.releaseDigest===task.releaseDigest&&row.version===task.version&&row.contractIds?.includes(expectedContract));
   const target=row=>row.operation==='story.inspect'&&row.inspection?.sourceId===sourceId&&row.inspection.tpIds?.includes(tpId);
   const inspectIndex=fragmentIndex<0?-1:after(fragmentIndex,target);
   const editIndex=!allowFixtureEdit?inspectIndex:inspectIndex<0?-1:after(inspectIndex,row=>row.operation==='story.patchTimePoint'
    &&row.args?.payload?.sourceId===sourceId&&row.args.payload.tpId===tpId&&row.args.payload.patch?.duration_source==='user_edit');
   const readbackIndex=editIndex<0?-1:after(editIndex,target);
   const continueIndex=readbackIndex<0?-1:after(readbackIndex,row=>row.operation==='skills.read'&&row.layer==='task'
    &&row.skillId===task.nextSkillId&&row.participationMode===profile);
   const stages={discovery:d,task:taskIndex,contract:fragmentIndex,inspect:inspectIndex,edit:editIndex,readback:readbackIndex,continue:continueIndex};
   const missingSteps=Object.entries(stages).filter(([,index])=>index<0).map(([name])=>name);
   const result={completePath:missingSteps.length===0,matchingSkillId:task.skillId,expectedContract,stages,missingSteps};
   if(result.completePath)return result;
   if(best.matchingSkillId===null||missingSteps.length<best.missingSteps.length)best=result;
  }
 }
 return best;
}
