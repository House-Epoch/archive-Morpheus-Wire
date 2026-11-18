/** Construct Studio fields from the authoritative owner read model on every durable workspace read. */
export function applyStoryView(workspace, view) {
  const s=workspace.story;
  s.source_id=view.sourceId;
  const names=new Map(view.entities.map(e=>[e.entityId,e.displayLabel]));
  s.entities=view.entities.map(e=>({entityId:e.entityId,name:e.displayLabel,description:e.baseAppearance,entityClass:e.entityClass}));
  s.characters=s.entities.filter(e=>e.entityClass==='character');
  s.locations=s.entities.filter(e=>e.entityClass==='location');
  s.props=s.entities.filter(e=>e.entityClass==='prop');
  s.timePoints=view.timePoints.map(tp=>({
    tp_id:tp.tpId,ordinal:tp.ordinal,revision:tp.revision,source_text:tp.sourceText,
    duration_seconds:tp.durationSeconds,duration_range:tp.durationRange,duration_assumptions:tp.durationAssumptions,
    duration_source:tp.durationSource,timeAnchorMode:tp.contractTimeAnchorMode,
    audio_anchor_asset_id:tp.audioAnchorAssetId,timing_group_ref:tp.timingGroupRef,
    location_entity_id:tp.locationEntityId,present_entity_ids:tp.presentEntityIds,mentioned_entity_ids:tp.mentionedEntityIds,
    sequence_ref:tp.sequenceRef,sequence_boundary:tp.sequenceBoundary,relationships:tp.relationships,
    action_summary:tp.actionSummary,dialogue:tp.dialogue.map(l=>({...l,speaker:names.get(l.speaker_entity_id) ?? null})),
  }));
  return workspace;
}

export function buildStoryGraph(proj) {
  const s=proj.story;
  const entities=s.entities ?? [
    ...(s.characters ?? []).map(e=>({...e,entityClass:'character'})),
    ...(s.locations ?? []).map(e=>({...e,entityClass:'location'})),
    ...(s.props ?? []).map(e=>({...e,entityClass:'prop'})),
  ];
  const types={character:'L4.CAST',location:'L3.LOCATION',prop:'L4.PROP',creature:'L4.CAST'};
  const nodes=entities.map(e=>({id:e.entityId,type:types[e.entityClass] ?? 'L4.ENTITY',label:e.name}));
  const known=new Set(nodes.map(n=>n.id)), timepoints=[], edges=[];
  let cursor=0;
  for (const [index,tp] of (s.timePoints ?? []).entries()) {
    const point={id:tp.tp_id,index:index+1,label:tp.label ?? tp.action_summary ?? tp.tp_id};
    const duration=Number(tp.duration_seconds);
    if (cursor!==null && Number.isFinite(duration) && duration>0) {
      point.start=cursor;
      cursor=Math.round((cursor+duration)*24000)/24000;
      point.end=cursor;
    } else cursor=null;
    timepoints.push(point);
    const participants=new Set([tp.location_entity_id,...(tp.present_entity_ids ?? []),...(tp.mentioned_entity_ids ?? [])]);
    const addEvent=(id,type,label,props) => {
      nodes.push({id,type,label,props});
      edges.push({source:id,target:point.id,kind:'time_point'});
    };
    if (tp.action_summary) addEvent(point.id+'/action','L5.ACTION',tp.action_summary,{});
    for (const [i,line] of (tp.dialogue ?? []).entries()) {
      const id=point.id+'/dialogue/'+(i+1);
      addEvent(id,'L5.DIALOGUE',line.text,{speaker:line.speaker,delivery_mode:line.delivery_mode});
      participants.add(line.speaker_entity_id);
      if (known.has(line.speaker_entity_id)) edges.push({source:id,target:line.speaker_entity_id,kind:'speaker'});
    }
    for (const id of participants) if (known.has(id)) edges.push({source:id,target:point.id,kind:'time_point'});
  }
  return {project:{id:proj.project_id,name:proj.name},timepoints,nodes,edges};
}
