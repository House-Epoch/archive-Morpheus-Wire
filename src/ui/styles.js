// The desktop app's dark theme (apps/morpheus-studio/src/index.css): bg #060b12, accent #65d3ff, warm #f3bf74.
export const css = `
:root{color-scheme:dark;--bg:#060b12;--panel:#0b1420;--panel-2:#101c2a;--line:#1f3044;--line-2:#294258;--text:#eff6ff;--muted:#a4b5c8;--faint:#6a7a8d;
 --accent:#65d3ff;--warm:#f3bf74;--ok:#3bd4a0;--bad:#ff7c7c;--radius:16px;--drawer:min(380px,100%);font-family:Manrope,'Segoe UI',system-ui,sans-serif}
*{box-sizing:border-box}html,body,#root{height:100%}body{margin:0;background:var(--bg);color:var(--text);-webkit-font-smoothing:antialiased}
button,input,select,textarea{font:inherit;color:inherit}
button{cursor:pointer;min-height:40px;padding:0 14px;border-radius:10px;border:1px solid var(--line-2);background:var(--panel-2);font-size:13px;font-weight:600}
button:hover{border-color:var(--accent)}button:disabled{opacity:.5;cursor:default}
button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--warm);outline-offset:2px}
.primary{border-color:var(--accent);background:#0d2533}
.shell{min-height:100%;display:flex;flex-direction:column}
.shell.inspector{height:100%;overflow:hidden}
.top{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 14px;border-bottom:1px solid var(--line);flex:none}
.brand{display:flex;align-items:center;gap:10px;min-width:0}.brand img{width:26px;height:26px}
.word{font-size:12px;font-weight:700;letter-spacing:.22em;white-space:nowrap}.word em{font-style:normal;color:var(--accent)}
.chip{padding:4px 10px;border-radius:999px;background:var(--panel-2);border:1px solid var(--line-2);font-size:12px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:220px}
.chip-button{min-height:30px;padding:0 10px;border-radius:999px;font-size:12px}
.icon{width:38px;padding:0;display:grid;place-items:center;font-size:20px;line-height:1}
.tabs{display:flex;gap:6px;padding:10px 14px 0;overflow-x:auto;flex:none;scrollbar-width:none}
.tabs button{color:var(--muted);flex:none}.tabs button[aria-selected=true]{border-color:var(--accent);color:var(--text);background:#0d2533}
.body{padding:14px;flex:1;min-height:0}
.inspector .stage{position:relative;flex:1;min-height:0;display:flex}
.inspector .stage .body{overflow:auto;transition:margin-right .22s ease}
@media (min-width:900px){.inspector .stage.has-drawer .body{margin-right:var(--drawer)}}
.graph{position:relative;overflow-x:hidden;overflow-y:auto;border-radius:12px;background:radial-gradient(70% 80% at 50% 40%,#0f1a2b,#070c14);border:1px solid var(--line);max-height:560px}
.inspector .graph{max-height:none;min-height:100%}
.col{position:absolute;font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:var(--faint)}
.node{position:absolute;display:flex;flex-direction:column;border-radius:12px;border:1px solid;background:#0e1424;padding:0;text-align:left;min-height:0}
.node.pill{flex-direction:row;align-items:center;gap:8px;padding:0 12px;border-radius:999px}
.node.card{padding:4px}
.node[aria-pressed=true]{box-shadow:0 0 0 2px var(--warm),0 0 18px rgba(243,191,116,.35)}
.frame{height:66px;border-radius:8px;overflow:hidden;background:#162238;display:grid;place-items:center}
.frame img,.frame video{width:100%;height:100%;object-fit:cover;display:block}
.frame.big{height:auto;aspect-ratio:16/10}
.label{display:flex;align-items:center;gap:7px;font-size:12px;font-weight:600;padding:0 6px;flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.dot{width:7px;height:7px;border-radius:50%;flex:none}
.empty{padding:28px;text-align:center;color:var(--muted);font-size:14px}
.slideout{position:absolute;top:0;right:0;bottom:0;width:var(--drawer);overflow-y:auto;padding:14px 16px 18px;display:flex;flex-direction:column;gap:10px;
 background:var(--panel);border-left:1px solid var(--line-2);box-shadow:-18px 0 40px rgba(0,0,0,.45);transition:transform .22s ease;animation:slide-in .22s ease;z-index:5;touch-action:pan-y}
@keyframes slide-in{from{transform:translateX(100%)}to{transform:translateX(0)}}
.grip{width:4px;height:44px;border-radius:4px;background:var(--line-2);position:absolute;left:6px;top:calc(50% - 22px);cursor:grab}
.slideout h3{margin:0;font-size:16px;overflow-wrap:anywhere}.slideout p{margin:0;font-size:13px;color:var(--muted);line-height:1.5}
.kv{display:grid;grid-template-columns:minmax(80px,auto) 1fr;gap:4px 12px;font-size:12px;margin:0}.kv dt{color:var(--faint)}.kv dd{margin:0;overflow-wrap:anywhere}
.linked{display:flex;flex-direction:column;gap:6px}
.linked button{display:flex;align-items:center;gap:8px;min-height:34px;font-weight:500;text-align:left}.linked small{margin-left:auto;color:var(--faint);font-weight:400}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.tile{border-radius:12px;border:1px solid var(--line);background:var(--panel);overflow:hidden;display:flex;flex-direction:column;padding:0;text-align:left;min-height:0}
.tile[aria-pressed=true]{border-color:var(--accent)}.tile:disabled{opacity:1;cursor:default}
.tile .frame{height:110px;border-radius:0}
.tile .meta{padding:8px 10px;font-size:12px;color:var(--muted);display:flex;flex-direction:column;gap:2px;font-weight:400}
.tile .meta b{color:var(--text);font-weight:600}
.timeline{list-style:none;margin:0;padding:0 0 0 14px;display:flex;flex-direction:column;gap:10px;border-left:2px solid var(--line-2)}
.timeline li{position:relative}
.beat{width:100%;display:flex;align-items:flex-start;gap:12px;padding:10px 12px;text-align:left;font-weight:400;min-height:0}
.beat[aria-pressed=true]{border-color:var(--warm)}
.beat .step{flex:none;width:26px;height:26px;border-radius:50%;display:grid;place-items:center;background:#0d2533;border:1px solid var(--accent);font-size:12px;font-weight:700;margin-left:-28px;margin-right:-4px}
.beat .frame{flex:none;width:96px;height:60px}
.beat-text{display:flex;flex-direction:column;gap:3px;min-width:0}.beat-text b{font-size:14px}.beat-text small{color:var(--muted);font-size:12px;line-height:1.45}
.with{display:flex;flex-wrap:wrap;gap:5px;margin-top:3px}.with .chip{padding:2px 8px;font-size:11px}
.player{border-radius:12px;overflow:hidden;background:#000;border:1px solid var(--line);aspect-ratio:16/9;display:grid;place-items:center}
.player video{width:100%;height:100%;display:block}
.inline{display:flex;flex-direction:column;gap:12px}
.stats{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13px;color:var(--muted)}.stats b{color:var(--text);font-size:15px}
.strip{display:flex;gap:10px;overflow-x:auto;padding-bottom:4px;scroll-snap-type:x mandatory}
.thumb{flex:none;width:132px;padding:4px;border-radius:12px;border:1px solid;background:#0e1424;display:flex;flex-direction:column;gap:6px;scroll-snap-align:start;min-height:0}
.thumb .frame{height:84px}.thumb .label{padding:0 2px 2px}
.list{display:flex;flex-direction:column;gap:6px}
.list button{display:flex;justify-content:space-between;align-items:center;gap:12px;text-align:left;font-weight:500}
.list small{color:var(--faint)}
.status{font-size:12px;color:var(--muted)}.error{color:var(--bad);font-size:13px}
label.field{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--muted)}
input[type=text],select{min-height:40px;border-radius:10px;border:1px solid var(--line-2);background:var(--panel-2);padding:0 10px}
@media (max-width:480px){.word{display:none}.body{padding:10px}.grid{grid-template-columns:1fr 1fr}.beat .frame{width:72px;height:48px}}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
`;
