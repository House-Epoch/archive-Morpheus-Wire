import {uiStack} from './ui-stack.js';
const s=await uiStack();
console.log(s.url);
process.on('SIGTERM',async()=>{await s.close();process.exit();});
