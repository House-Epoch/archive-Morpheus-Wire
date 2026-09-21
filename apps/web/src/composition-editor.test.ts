import {describe,it,expect} from 'vitest';
import {compositionEditorReducer as reduce,newCompositionEditor,sameComposition,readCompositionDraft} from './composition-editor';
import type {CompositionState} from '@morpheus-wire/contracts';
const empty:CompositionState={schema_version:'1.0',tracks:[],items:[]};
const edited:CompositionState={...empty,tracks:[{id:'00000000-0000-4000-8000-000000000001',name:'Video 1',kind:'video',muted:false}]};
describe('production draft history',()=>{
 it('undoing back to the saved state is clean, but saving does not erase meaningful undo',()=>{
  let editor=reduce(newCompositionEditor(empty),{type:'edit',state:edited});expect(sameComposition(editor.state,editor.baseline)).toBe(false);
  editor=reduce(editor,{type:'undo'});expect(sameComposition(editor.state,editor.baseline)).toBe(true);
  editor=reduce(editor,{type:'redo'});editor=reduce(editor,{type:'saved',state:edited});expect(sameComposition(editor.state,editor.baseline)).toBe(true);
  editor=reduce(editor,{type:'undo'});expect(sameComposition(editor.state,editor.baseline)).toBe(false);expect(editor.state.items).toEqual([]);
 });
 it('restores matching revision history and rejects another production revision',()=>{
  const raw=JSON.stringify({base_revision:'revision-a',state:edited,history:[empty],redo:[]});const result=readCompositionDraft(raw,'revision-a');
  const editor=reduce(newCompositionEditor(),{type:'load',baseline:empty,draft:result.draft});expect(reduce(editor,{type:'undo'}).state).toEqual(empty);
  expect(readCompositionDraft(raw,'revision-b')).toEqual({stale:true});expect(readCompositionDraft(null,null)).toEqual({stale:false});
 });
 it('discard and production load clear all prior history, while a new edit clears redo',()=>{
  let editor=reduce(newCompositionEditor(),{type:'edit',state:edited});editor=reduce(editor,{type:'discard'});expect(editor).toEqual(newCompositionEditor());
  editor=reduce(reduce(reduce(editor,{type:'edit',state:edited}),{type:'undo'}),{type:'edit',state:edited});expect(editor.redo).toEqual([]);
  expect(reduce(editor,{type:'load',baseline:empty})).toEqual(newCompositionEditor());
 });
});
