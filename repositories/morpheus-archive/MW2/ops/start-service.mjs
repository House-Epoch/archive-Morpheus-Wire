const service=process.env.MW2_SERVICE??'api';
const entries={api:'../apps/api/src/server.ts',worker:'../apps/worker/src/server.ts','render-worker':'../apps/render-worker/src/server.ts'};
if(!(service in entries)){console.error(JSON.stringify({event:'invalid_configuration',keys:['MW2_SERVICE']}));process.exit(1);}
try{await import(entries[service]);}catch{console.error(JSON.stringify({event:'service_start_failed',service}));process.exit(1);}
