import {createApp} from './app.js';
const port=Number(process.env.PORT||3000);
const server=createApp().listen(port,'0.0.0.0',()=>console.log(JSON.stringify({event:'listening',port})));
server.requestTimeout=30000;server.headersTimeout=15000;server.keepAliveTimeout=5000;
process.on('SIGTERM',()=>{server.close(()=>process.exit(0));setTimeout(()=>process.exit(1),10000).unref();});
