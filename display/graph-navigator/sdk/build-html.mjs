import {readFile,mkdir,writeFile} from 'node:fs/promises';
const js=await readFile(new URL('../dist-sdk/widget.js',import.meta.url),'utf8');
const css=await readFile(new URL('../dist-sdk/widget.css',import.meta.url),'utf8');
await mkdir(new URL('../../../dist/',import.meta.url),{recursive:true});
await writeFile(new URL('../../../dist/graph-widget.html',import.meta.url),
'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><style>html,body{margin:0;width:100%;height:640px;overflow:hidden}#graph{height:640px}#status{padding:24px;font:14px system-ui}'+css+'</style></head><body><p id="status">Waiting for the project graph…</p><div id="graph"></div><script>'+js.replaceAll('</script','<\\/script')+'</script></body></html>');
