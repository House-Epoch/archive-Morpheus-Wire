import { describe,expect,it } from 'vitest';
import { assignTrainingSplits } from './training-governance.js';
describe('training split leakage protection',()=>{
 it('keeps revisions from one story in one split',()=>{
  const split=assignTrainingSplits([{id:'1',project_id:'a',source_hashes:['a']},{id:'2',project_id:'a',source_hashes:['b']},{id:'3',project_id:'b',source_hashes:['c']}],20);expect(split['1']).toBe(split['2']);expect(split['3']).not.toBe(split['1']);
 });
 it('groups exact shared sources even in different projects',()=>{
  expect(()=>assignTrainingSplits([{id:'1',project_id:'a',source_hashes:['shared']},{id:'2',project_id:'b',source_hashes:['shared']}],20)).toThrow(/independent/);
 });
 it('groups lexical near duplicates across stories before splitting',()=>{
  const text='The little silver fox crossed the old bridge as the evening lights faded behind the mountain village and the river grew silent.';
  const split=assignTrainingSplits([{id:'1',project_id:'a',source_hashes:['a'],source_texts:[text]},{id:'2',project_id:'b',source_hashes:['b'],source_texts:[text.toUpperCase()]},{id:'3',project_id:'c',source_hashes:['c'],source_texts:['Orchard workers collect blue apples in a dry stone courtyard.']}],20);expect(split['1']).toBe(split['2']);expect(split['3']).not.toBe(split['1']);
 });
});
