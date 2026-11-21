import { readFile } from 'node:fs/promises';
import { createApp } from './core/app.js';
import { logLine } from './core/log.js';
import { service } from './service.js';

const ui = service.uiFile ? await readFile(new URL('../' + service.uiFile, import.meta.url), 'utf8') : null;
const port = Number(process.env.PORT || 3000);
const app = createApp({ service: { ...service, ui } });
const server = app.listen(port, '0.0.0.0', () => logLine({ event: 'listening', port, service: service.name }));
// The media job queue (QUEUE_RUNNER_ENABLED=true): approved jobs to the provider, results back, held handoffs to Story Atom.
if (app.locals.queueRunner) app.locals.queue.start(Number(process.env.QUEUE_INTERVAL_MS || 5000));
server.requestTimeout = 30000;
server.headersTimeout = 15000;
server.keepAliveTimeout = 5000;
process.on('SIGTERM', () => {
  app.locals.queue.stop();
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 8000).unref();
});
