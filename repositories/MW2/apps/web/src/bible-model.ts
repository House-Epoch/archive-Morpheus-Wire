import type {CanonRow,Evidence} from './CanonReviewEditor';

/** Client-side view of the committed Bible. Field names follow the contract; labels shown to people come from `labels`. */
export type Dossier=Record<string,any>&{kind?:'cast'|'location'|'prop'|'other'};
export type EntityRow=CanonRow&{tag?:string;dossier?:Dossier;canon_origin?:string};
export type StateChange={entity_id?:string;entity_key:string;aspect:string;from_state_key:string|null;to_state_key:string|null;description:string};
export type EventRow=CanonRow&{location_entity_id?:string|null;sequence_index?:number|null;state_changes?:StateChange[];source_scope?:{source_sections?:{title:string;line_start:number;line_end:number}[]}};
export type NotebookPage={page_key:string;kind:string;title:string;body:string;links:string[];anchor_ids:string[];iteration:number;created_at:string};
export type Proposal={id:string;revision_id:string;entity_id:string;entity_revision_id:string;instruction:string;status:string;proposal:null|{display_name:string;aliases:string[];summary:string;appearance:string;psychology:string;voice:string;dossier:Dossier;rationale:string;caution:string;unchanged:boolean};changes:string[];impact:Record<string,any>;error_code:string|null;created_at:string;decided_at:string|null;decision_reason:string|null;operation_status?:string;estimated_cost_usd?:string|null};
export type ApprovalStatus={status:'none'|'approved'|'stale';snapshot_hash:string;blockers:string[];open_items:number;scope:{identities:number;events:number;dialogues:number;open_findings:number;candidate_dialogues:number;unreviewed_identities:number;style_revision_id:string|null};latest:null|{id:string;created_at:string;note:string;acknowledged_open_items:number}};
export type Bible=Record<string,CanonRow[]>&{entities?:EntityRow[];events?:EventRow[];knowledge_notebook_pages?:NotebookPage[];bible_edit_proposals?:Proposal[];bible_approval?:ApprovalStatus;style?:null|{revision_id:string;resolved_style_prefix:string;intent:any;updated_at:string}};
export type {Evidence};

/** Product language for contract vocabulary. Never show a raw enum when a label exists. */
export const labels:Record<string,string>={
 cast:'Cast',location:'Locations',prop:'Props',vehicle:'Vehicles',animal:'Animals',other:'Other',
 established:'Established identity',unresolved:'Unresolved identity',unreviewed:'Needs classification',
 appearance_state:'Appearance',age_branch:'Life stage',possession:'Possession',condition:'Condition',relationship:'Relationship',knowledge:'Knowledge',
 infant:'Infant',child:'Child',adolescent:'Adolescent',young_adult:'Young adult',adult:'Adult',middle_aged:'Middle-aged',elder:'Elder',unknown:'Not established',
 interior:'Interior',exterior:'Exterior',mixed:'Interior and exterior',vehicle_interior:'Vehicle interior',abstract:'Abstract space',
 static:'Fixed in place',movable:'Can be moved',attachable:'Can be carried or attached',articulated:'Has moving parts',stateful:'Changes state',living:'Living',
 contradiction:'Contradiction',uncertainty:'Open question',analysis:'From source reading',incremental_analysis:'Updated by a later reading',review:'Corrected in review',edit_proposal:'Changed with Astra',library_import:'Imported from library',
 drafting:'Astra is drafting',proposed:'Awaiting your decision',applied:'Applied',rejected:'Declined',blocked:'Could not draft',
 none:'Not yet approved',approved:'Approved',stale:'Changed since approval',
 bible_has_no_identities:'Read at least one source first.',project_style_required:'Set the visual direction in Style before approving.',identities_need_classification:'Some identities still need classification in Review.',analysis_in_progress:'Wait for the current reading to finish.',
 overview:'Overview',chronology:'Chronology',open_questions:'Open questions',tone_and_style:'Tone and style',theme:'Themes',
};
export const label=(key:string|undefined|null)=>key?labels[key]??key.replaceAll('_',' '):'';
export const kindLabel=(kind:string|undefined)=>kind==='cast'?'Cast member':kind==='location'?'Location':kind==='prop'?'Prop':kind==='vehicle'?'Vehicle':kind==='animal'?'Animal':'Other identity';
export const stateName=(entity:EntityRow|undefined,key:string|null)=>{if(!key)return null;const d=entity?.dossier;const items=[...(d?.age_branches??[]),...(d?.appearance_states??[]),...(d?.states??[])];return items.find((s:any)=>s.key===key)?.label??key.replaceAll('_',' ');};
export const hasContent=(value:unknown):boolean=>Array.isArray(value)?value.length>0:typeof value==='string'?value.trim().length>0:typeof value==='object'&&value!==null?Object.values(value).some(hasContent):false;
