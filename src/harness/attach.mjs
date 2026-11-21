// TEST HARNESS — subscribes to the Story Atom service bus. The core never knows it is being measured.
//   run-start / job-done  -> navigator mirror
//   stage-finished        -> clinical stage record
//   run-finished          -> clinical run record + PDF report
import { bus, dirOf } from '../../story-atom/service/core.mjs';
import { publish } from './navigator_mirror.mjs';
import * as REC from '../telemetry/stage_recorder.mjs';
export function attach() {
  bus.on('update', e => {
    if (!e?.run) return;
    try {
      const dir = dirOf(e.run);
      if (e.type === 'run-start' || e.type === 'job-done' || e.type === 'control') publish(dir);
      if (e.type === 'stage-finished') REC.recordStage(dir, e.stage);
      if (e.type === 'run-finished') { publish(dir); if (REC.recordRun(dir)) REC.spawnReport(); }
    } catch (err) { console.error('[harness]', e.type, err.message); }
  });
  console.log('[harness] attached: navigator mirror + clinical recorder');
}
