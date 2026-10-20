import {test} from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { tagReference, buildIngredientSheet } from '../src/core/execution/image-preparation.js';

const source=()=>sharp({create:{width:480,height:320,channels:3,background:'#b2c3d4'}}).png().toBuffer();
test('identity label is a derived PNG with unchanged original and stable bytes',async()=>{
 const original=await source(), copy=Buffer.from(original);
 const a=await tagReference(original,{label:'JULIE',cid:'character_julie',sourceRevision:'v1'});
 const b=await tagReference(original,{label:'JULIE',cid:'character_julie',sourceRevision:'v1'});
 assert.deepEqual(original,copy);
 assert.equal(a.sha256,b.sha256);
 assert.equal(a.derivative_key,b.derivative_key);
 assert.notDeepEqual(a.bytes,original);
 assert.deepEqual([ (await sharp(a.bytes).metadata()).width, (await sharp(a.bytes).metadata()).height ],[480,320]);
 assert.equal(a.label,'JULIE');
});
test('identity and source revision are required',async()=>{
 await assert.rejects(async()=>tagReference(await source(),{label:'JULIE',cid:'character_julie'}),/reference_provenance_required/);
 await assert.rejects(async()=>tagReference(await source(),{label:'',cid:'character_julie',sourceRevision:'v1'}),/invalid_identity_label/);
});
test('sheets require tagged matching graph identities',async()=>{
 const bytes=await source();
 const tag=await tagReference(bytes,{label:'JULIE',cid:'character_julie',sourceRevision:'v1'});
 const sheet=await buildIngredientSheet('cast',[{cid:'character_julie',plates:[tag]}]);
 assert.equal(sheet.manifest.length,1);
 assert.equal((await sharp(sheet.bytes).metadata()).format,'png');
 await assert.rejects(()=>buildIngredientSheet('cast',[{cid:'character_evan',plates:[tag]}]),/ingredient_identity_mismatch/);
 await assert.rejects(()=>buildIngredientSheet('cast',[{cid:'character_julie',plates:[{bytes}]}]),/untagged_ingredient/);
});

