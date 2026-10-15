// The desktop app's dark theme (apps/morpheus-studio/src/index.css): bg #060b12, accent #65d3ff, warm #f3bf74.
export const css = `
:root{color-scheme:dark;--bg:#060b12;--panel:#0b1420;--panel-2:#101c2a;--line:#1f3044;--line-2:#294258;--text:#eff6ff;--muted:#a4b5c8;--faint:#6a7a8d;
 --accent:#65d3ff;--warm:#f3bf74;--ok:#3bd4a0;--bad:#ff7c7c;--radius:16px;font-family:Manrope,'Segoe UI',system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);-webkit-font-smoothing:antialiased}
button,input,select,textarea{font:inherit;color:inherit}
button{cursor:pointer;min-height:40px;padding:0 14px;border-radius:10px;border:1px solid var(--line-2);background:var(--panel-2);font-size:13px;font-weight:600}
button:hover{border-color:var(--accent)}button:disabled{opacity:.5;cursor:default}
button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--warm);outline-offset:2px}
.primary{border-color:var(--accent);background:#0d2533}
.shell{min-height:100%;display:flex;flex-direction:column}
.top{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 14px;border-bottom:1px solid var(--line)}
.brand{display:flex;align-items:center;gap:10px;min-width:0}.brand img{width:26px;height:26px}
.word{font-size:12px;font-weight:700;letter-spacing:.22em;white-space:nowrap}.word em{font-style:normal;color:var(--accent)}
.chip{padding:4px 10px;border-radius:999px;background:var(--panel-2);border:1px solid var(--line-2);font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:220px}
.icon{width:38px;padding:0;display:grid;place-items:center}
.tabs{display:flex;gap:8px;padding:12px 14px 0;flex-wrap:wrap}
.tabs button[aria-selected=true]{border-color:var(--accent);color:var(--text)}.tabs button{color:var(--muted)}
.body{padding:14px;flex:1;min-height:0}
.graph{position:relative;overflow-x:hidden;overflow-y:auto;border-radius:12px;background:radial-gradient(70% 80% at 50% 40%,#0f1a2b,#070c14);border:1px solid var(--line);max-height:560px}
.graph.full{max-height:none}
.col{position:absolute;font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--faint)}
.node{position:absolute;display:flex;flex-direction:column;border-radius:12px;border:1px solid;background:#0e1424;padding:0;text-align:left;min-height:0}
.node.pill{flex-direction:row;align-items:center;gap:8px;padding:0 12px;border-radius:999px}
.node.card{padding:4px}
.node[aria-pressed=true]{box-shadow:0 0 0 2px var(--warm),0 0 18px rgba(243,191,116,.35)}
.frame{height:66px;border-radius:8px;overflow:hidden;background:#162238;display:grid;place-items:center}
.frame img,.frame video{width:100%;height:100%;object-fit:cover;display:block}
.label{display:flex;align-items:center;gap:7px;font-size:12px;font-weight:600;padding:0 6px;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.dot{width:7px;height:7px;border-radius:50%;flex:none}
.empty{padding:28px;text-align:center;color:var(--muted);font-size:14px}
.drawer{margin-top:12px;padding:14px;border-radius:12px;background:var(--panel);border:1px solid var(--line);display:flex;flex-direction:column;gap:10px}
.drawer h3{margin:0;font-size:15px}.drawer p{margin:0;font-size:13px;color:var(--muted);line-height:1.5}
.kv{display:grid;grid-template-columns:minmax(80px,auto) 1fr;gap:4px 12px;font-size:12px}.kv dt{color:var(--faint)}.kv dd{margin:0;overflow-wrap:anywhere}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.tile{border-radius:12px;border:1px solid var(--line);background:var(--panel);overflow:hidden;display:flex;flex-direction:column}
.tile .frame{height:110px;border-radius:0}
.tile .meta{padding:8px 10px;font-size:12px;color:var(--muted);display:flex;flex-direction:column;gap:2px}
.tile .meta b{color:var(--text);font-weight:600}
.world h4{margin:14px 0 8px;font-size:12px;letter-spacing:.12em;text-transform:uppercase;color:var(--faint)}
.list{display:flex;flex-direction:column;gap:6px}
.list button{display:flex;justify-content:space-between;align-items:center;gap:12px;text-align:left;font-weight:500}
.list small{color:var(--faint)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0a111c;border:1px solid var(--line);border-radius:10px;padding:12px;font:12px 'JetBrains Mono','Cascadia Mono',Consolas,monospace;max-height:420px;overflow:auto;margin:0}
.actions{display:flex;gap:8px;flex-wrap:wrap;padding:0 14px 14px}
.status{font-size:12px;color:var(--muted)}.error{color:var(--bad);font-size:13px}
label.field{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--muted)}
input[type=text],select{min-height:40px;border-radius:10px;border:1px solid var(--line-2);background:var(--panel-2);padding:0 10px}
@media (max-width:480px){.word{display:none}.body{padding:10px}.grid{grid-template-columns:1fr 1fr}}
@media (prefers-reduced-motion:reduce){*{transition:none!important}}
`;
