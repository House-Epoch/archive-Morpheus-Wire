import { createServer } from 'node:http';
import { withBrand } from './brand.js';
import { createApp } from './core/app.js';
import { createAdapter } from './sdk-adapter.js';
import { service } from './service.js';

// Only legacy OAuth/provider routes are reachable through the compatibility shell.
// No SDK graph engine, filesystem graph, agent runner or duplicate ingest worker.
const legacy=withBrand(createApp({service:{...service,ui:null}}));
const port=Number(process.env.PORT||3000);
const server=createServer(createAdapter({legacy})).listen(port,'0.0.0.0',()=>console.log(JSON.stringify({event:'listening',port,service:'storyatom-sdk-adapter'})));
server.requestTimeout=35000;
server.headersTimeout=15000;
server.keepAliveTimeout=5000;
process.on('SIGTERM',()=>{
  server.close(()=>process.exit(0));
  setTimeout(()=>process.exit(1),10000).unref();
});
