import { readFile } from 'node:fs/promises';
import { withBrand } from './brand.js';
import { createApp } from './core/app.js';
import { service } from './service.js';

const ui = service.uiFile ? await readFile(new URL('../' + service.uiFile, import.meta.url), 'utf8') : null;
const port = Number(process.env.PORT || 3000);
const server = withBrand(createApp({ service: { ...service, ui } })).listen(port, '0.0.0.0', () => console.log(JSON.stringify({ event: 'listening', port, service: service.name })));
server.requestTimeout = 30000;
server.headersTimeout = 15000;
server.keepAliveTimeout = 5000;
process.on('SIGTERM', () => {
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(1), 10000).unref();
});
