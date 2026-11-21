import {describe,expect,it} from 'vitest';
import {resolveRequiredWorkers} from './readiness.js';

describe('API readiness worker gate',()=>{
 it('requires worker and render-worker for the API unless explicitly overridden',()=>{
  expect(resolveRequiredWorkers({service:'api'},{})).toEqual(['worker','render-worker']);
  expect(resolveRequiredWorkers({service:'worker'},{})).toEqual([]);
  expect(resolveRequiredWorkers({service:'render-worker'},{})).toEqual([]);
  expect(resolveRequiredWorkers({service:'api'},{MW2_REQUIRED_WORKERS:''})).toEqual([]);
  expect(resolveRequiredWorkers({service:'api'},{MW2_REQUIRED_WORKERS:'worker'})).toEqual(['worker']);
  expect(resolveRequiredWorkers({service:'api',requiredWorkers:[]},{})).toEqual([]);
 });
});
