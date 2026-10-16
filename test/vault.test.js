import test from 'node:test';
import assert from 'node:assert/strict';
import {vaultManifest} from '../src/vault.js';
test('vault projection has stable paths and backlinks without duplicating canon',()=>{
 const graph={project_id:'p',graph_revision:7,nodes:[{id:'a',level:1,type:'theme',label:'Trust'},{id:'b',level:4,type:'characters',label:'Mara',time_ref:'t1'}],edges:[{source_id:'a',target_id:'b',type:'influences'}]};
 const a=vaultManifest(graph),b=vaultManifest(graph);
 assert.deepEqual(a,b);
 assert.equal(a.export_is_projection,true);
 assert.equal(a.notes[1].backlinks[0].from,'a');
 assert.ok(a.notes[0].path.startsWith('01-root/'));
 assert.ok(a.notes[1].path.startsWith('04-entities/'));
});
