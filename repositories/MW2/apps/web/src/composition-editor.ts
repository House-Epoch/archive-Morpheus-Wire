import {CompositionStateSchema,type CompositionState} from '@morpheus-wire/contracts';

export const emptyComposition:CompositionState={schema_version:'1.0',tracks:[],items:[]};
export const sameComposition=(a:CompositionState,b:CompositionState)=>JSON.stringify(a)===JSON.stringify(b);
export type CompositionDraft={base_revision:string|null;state:CompositionState;history:CompositionState[];redo:CompositionState[]};
export type CompositionEditorState={state:CompositionState;baseline:CompositionState;history:CompositionState[];redo:CompositionState[]};
export const newCompositionEditor=(state:CompositionState=emptyComposition):CompositionEditorState=>({state,baseline:state,history:[],redo:[]});
type Action={type:'load';baseline:CompositionState;draft?:CompositionDraft}|{type:'edit';state:CompositionState}|{type:'saved';state:CompositionState}|{type:'undo'}|{type:'redo'}|{type:'discard'};
export function compositionEditorReducer(current:CompositionEditorState,action:Action):CompositionEditorState{
 switch(action.type){
  case 'load':return {baseline:action.baseline,state:action.draft?.state??action.baseline,history:action.draft?.history??[],redo:action.draft?.redo??[]};
  case 'edit':return sameComposition(current.state,action.state)?current:{...current,state:action.state,history:[...current.history.slice(-49),current.state],redo:[]};
  case 'saved':return {...current,state:action.state,baseline:action.state};
  case 'undo':return current.history.length?{...current,state:current.history.at(-1)!,history:current.history.slice(0,-1),redo:[current.state,...current.redo].slice(0,50)}:current;
  case 'redo':return current.redo.length?{...current,state:current.redo[0]!,history:[...current.history.slice(-49),current.state],redo:current.redo.slice(1)}:current;
  case 'discard':return newCompositionEditor(current.baseline);
 }
}
export function readCompositionDraft(raw:string|null,revision:string|null):{draft?:CompositionDraft;stale:boolean}{
 if(!raw)return {stale:false};
 const value=JSON.parse(raw);
 if(value.base_revision!==revision)return {stale:true};
 return {stale:false,draft:{base_revision:revision,state:CompositionStateSchema.parse(value.state),history:(value.history??[]).slice(-50).map((v:unknown)=>CompositionStateSchema.parse(v)),redo:(value.redo??[]).slice(0,50).map((v:unknown)=>CompositionStateSchema.parse(v))}};
}
