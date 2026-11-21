import postgres from 'postgres';
import { AnimaticWorker } from '../../api/src/animatic.js';
import { StagingObservationWorker } from '../../api/src/staging-observe.js';
import {startWorkerService} from '../../api/src/service-runtime.js';
import {serviceLogger} from '../../api/src/observability.js';
if(!process.env.DATABASE_URL)throw new Error('DATABASE_URL required');
const db=postgres(process.env.DATABASE_URL,{max:3,idle_timeout:20,connect_timeout:10});
const log=serviceLogger('render-worker');
await startWorkerService({kind:'render-worker',db,workers:[new AnimaticWorker(db,log),new StagingObservationWorker(db,log)],capabilities:['animatic.render','staging.observe']});
