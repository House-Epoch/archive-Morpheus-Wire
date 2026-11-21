const MEDIUMS=Object.freeze(['comic_book','storyboard','film_cut','trailer','music_video','animated_flipbook']);
const ROLES=Object.freeze(['concierge','orchestrator','worker','engine']);
const STOP=new Set(['a','an','the','on','of','to','for','with','and','or','my','me','an','existing','edit','editing','change','please']);
const words=value=>String(value ?? '').toLowerCase().match(/[a-z0-9_]+/g) ?? [];
const matches=(value,term)=>String(value ?? '').toLowerCase().includes(term);
function termsFor(query){
 const terms=new Set(words(query).filter(word=>word.length>1&&!STOP.has(word)));
 if([...terms].some(term=>['timing','duration','beat','beats','seconds','timepoint','timepoints','tp','pace'].includes(term)))
   for(const term of ['duration_seconds','duration','time_point','timepoint'])terms.add(term);
 return [...terms];
}

/** Deterministic metadata retrieval, not story semantics or execution authority. */
export function discoverSkillsForGoal(foundry,params={}){
 const goal=(params.goal ?? params.query ?? '').trim();
 const mediumInput=params.medium?.trim().toLowerCase(),medium=MEDIUMS.includes(mediumInput)?mediumInput:null;
 const notices=[];
 if(mediumInput&&!medium)notices.push({code:'unknown_medium',input:params.medium,
   message:'Medium means the output format, not the Story domain or task. This unrecognized filter was not applied; its text is used as a search only when no goal/query was supplied.'});
 const query=goal||(!medium&&mediumInput?mediumInput:'');
 const terms=termsFor(query);
 const entries=foundry.listPlaybooks();
 let candidates=entries.filter(entry=>(!params.role||entry.role===params.role||entry.layerRoles?.includes(params.role))
   &&(!medium||!Array.isArray(entry.mediums)||entry.mediums.includes(medium)));
 candidates=candidates.map((entry,index)=>{
   const matchedTerms=[];let score=0;
   const fields=[[entry.skillId,4],[entry.purpose,1],[(entry.ownedFacets ?? []).join(' '),4],
     [(entry.compatibleContracts ?? []).join(' '),3],[(entry.d12Tools ?? []).map(tool=>tool.name).join(' '),3],[(entry.aliases ?? []).join(' '),3]];
   for(const term of terms){let hits=0;for(const[value,weight]of fields)if(matches(value,term))hits+=weight;if(hits){score+=hits;matchedTerms.push(term);}}
   return{entry,score,matchedTerms,index};
 }).filter(item=>!terms.length||item.score>0).sort((a,b)=>b.score-a.score||a.index-b.index);
 const offset=params.cursor ?? 0,limit=params.limit ?? (query?3:6);
 if(offset>0&&offset>=candidates.length)throw Object.assign(new Error('Skill page is outside the matching result set; restart discovery at cursor0.'),{code:'skill_page_out_of_range'});
 const slice=candidates.slice(offset,offset+limit),remainingItems=Math.max(0,candidates.length-offset-slice.length);
 const timing=terms.includes('duration_seconds');
 const items=slice.map(({entry,score,matchedTerms})=>({skillId:entry.skillId,version:entry.version,releaseDigest:entry.releaseDigest,
   role:entry.role,layerRoles:entry.layerRoles ?? [entry.role],purpose:String(entry.purpose ?? '').slice(0,240),
   compatibleContracts:timing?(entry.compatibleContracts ?? []).filter(id=>id==='story.time_point/1'):(entry.compatibleContracts ?? []).slice(0,3),
   score,matchedTerms:matchedTerms.slice(0,8),lifecycleState:entry.lifecycleState,
   read:{operation:'skills.read',payload:{skillId:entry.skillId,layer:'task',pinnedVersion:entry.version,expectedReleaseDigest:entry.releaseDigest,
     participationProfile:params.participationProfile ?? 'collaborate'}}}));
 return{layer:'entry',catalogVersion:foundry.catalogVersion,projectId:params.projectId ?? null,query:query||null,
   filterInterpretation:{role:params.role ?? null,mediumApplied:medium,mediumInput:params.medium ?? null,
     participationProfile:params.participationProfile ?? 'collaborate'},
   fieldGuide:{role:'Execution responsibility; primary role plus layerRoles. It does not select how involved the user is.',
     participationProfile:'User involvement: hands_on, collaborate or delegate; never spending authority.',
     medium:'Output format only. Omit when editing existing Story records.',validRoles:ROLES,validMediums:MEDIUMS},
   notices,totalItems:candidates.length,returnedCount:items.length,remainingItems,truncated:remainingItems>0,
   continuationCursor:remainingItems?offset+items.length:null,items,
   nextAction:items.length?'Read one returned task with its version/digest; then choose a compatible contract fragment.'
     :'No matching skills. Use a plain goal, omit role/medium filters or select a listed output medium. Do not enumerate invented medium names.',
   ...(timing?{taskGuidance:{compatibleContract:'story.time_point/1',readOperation:'story.inspect',editOperation:'story.patchTimePoint',
     note:'For an existing beat duration edit, inspect its owned revision and patch duration_seconds with duration_source=user_edit. Comprehension and audio generation are separate operations and require an explicit request.'}}:{}),
 };
}
