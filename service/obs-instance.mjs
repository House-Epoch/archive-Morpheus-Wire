// The one Story Atom logger, shared by every module that records an event. createApp() installs its logger with setObs();
// a module that runs before any app exists gets the default (events.jsonl under OBS_LOG_DIR or the repo's logs/).
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createObs } from './obs.mjs';

let current = null;
export const defaultLogDir = () => process.env.OBS_LOG_DIR || path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'logs');
export function getObs() {
  current ??= createObs({ service: 'sa', dir: defaultLogDir() });
  return current;
}
export function setObs(obs) { current = obs; }
