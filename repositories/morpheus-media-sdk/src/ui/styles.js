// Ported by value from the desktop studio (morpheuswire-local-electron apps/morpheus-studio/src): index.css tokens,
// components/studio/showcase.css (sc-*) and components/studio/projectGraph.css (pg-*). Class names keep the desktop's
// so the two can be compared line by line. Fonts fall back to system faces when Manrope and JetBrains Mono are absent.
export const css = `
:root{color-scheme:dark;--bg:#05070b;--sc-ink:#f4f6fa;--sc-sub:#aab6dc;--sc-faint:#8592b8;--sc-line:rgba(155,170,255,.12);--sc-line-2:rgba(155,170,255,.2);
 --sc-panel:#070a12;--sc-card:#0a0e19;--sc-accent:#b9c6ff;--sc-accent-2:#8df0ff;--grad:linear-gradient(110deg,#c4a6ff,#b9c6ff 55%,#8df0ff);--sc-good:#3bd4a0;--sc-amber:#f3bf74;--sc-violet:#9b85ff;--sc-pink:#ff7eb6;--sc-bad:#ff7c7c;
 --mono:'Cascadia Mono',Consolas,ui-monospace,monospace;font-family:'Segoe UI Variable Display','Segoe UI',Manrope,system-ui,sans-serif;scrollbar-color:rgba(190,178,255,.22) transparent}
*{box-sizing:border-box}html,body,#root{height:100%}
body{margin:0;background:var(--bg);color:var(--sc-ink);font-size:14px;line-height:1.5;-webkit-font-smoothing:antialiased}
button,input,select,textarea{font:inherit;color:inherit}
button{cursor:pointer}button:disabled{cursor:not-allowed}
:focus-visible{outline:2px solid var(--sc-accent);outline-offset:2px}
h1,h2,h3,p,dl,dd,ol,figure{margin:0}
.mono{font-family:var(--mono)}.faint{color:var(--sc-faint)}.sub{color:var(--sc-sub)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}

/* Shell and the three-view header */
.shell{min-height:100%;display:flex;flex-direction:column}
.shell.inspector{height:100%;overflow:hidden}
.top{flex:none;display:flex;align-items:center;gap:16px;min-height:52px;padding:0 16px;border-bottom:1px solid var(--sc-line);background:radial-gradient(120% 220% at 50% -60%,rgba(123,92,255,.18),transparent 60%),var(--sc-panel)}
.brand{display:flex;align-items:center;gap:8px;min-width:0}.brand img{width:28px;height:28px;flex:none}
.word{font-size:15px;font-weight:800;letter-spacing:-.01em;white-space:nowrap}.word em{font-style:normal;background:var(--grad);-webkit-background-clip:text;background-clip:text;color:transparent}
.crumb-sep{color:var(--sc-faint)}.crumb{font-size:14px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:240px}
.sc-tabs{display:flex;align-self:stretch;gap:4px}
.sc-tabs button{display:flex;align-items:center;justify-content:center;gap:7px;padding:0 12px;border:none;border-bottom:2px solid transparent;background:transparent;color:var(--sc-sub);font-size:14px;font-weight:700;min-height:44px}
.sc-tabs button[aria-selected=true]{color:var(--sc-ink);border-bottom-color:var(--sc-accent)}
.sc-count{min-width:20px;height:20px;padding:0 6px;border-radius:999px;background:rgba(155,170,255,.08);color:var(--sc-sub);font-size:11px;display:flex;align-items:center;justify-content:center}
.spacer{flex:1}
.pin{display:flex;align-items:center;gap:8px;height:34px;min-width:0;padding:0 4px 0 12px;border-radius:999px;border:1px solid rgba(185,198,255,.34);background:rgba(185,198,255,.10)}
.pin-label{font-size:12px;font-weight:700;color:var(--sc-accent-2);white-space:nowrap}
.pin-name{font-size:13px;font-weight:700;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:180px}
.pin-id{font-family:var(--mono);font-size:11px;color:var(--sc-sub);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:200px}
.dot{width:7px;height:7px;border-radius:50%;flex:none;background:var(--c,var(--sc-sub))}
.round{width:30px;height:30px;display:grid;place-items:center;padding:0;border:none;border-radius:50%;background:transparent;color:var(--sc-sub)}
.round:hover{color:var(--sc-ink);background:rgba(155,170,255,.08)}
.sc-btn{display:inline-flex;align-items:center;gap:6px;min-height:34px;padding:0 14px;border:1px solid rgba(155,170,255,.2);border-radius:999px;background:transparent;color:var(--sc-ink);font-size:12px;font-weight:600;white-space:nowrap}
.sc-btn:hover{background:rgba(155,170,255,.06)}.sc-btn.is-primary{border:0;background:var(--grad);color:#0b0e14;font-weight:700}.sc-btn.is-primary:hover{background:var(--grad);opacity:.92}
.sc-btn:disabled{opacity:.5}
@media (max-width:640px){
 .top{flex-wrap:wrap;gap:0 8px;padding:0 8px 0 12px}
 .top .brand{flex:1 1 120px;min-width:110px;min-height:48px}.word,.crumb-sep{display:none}.crumb{max-width:none}
 .top .sc-tabs{order:5;flex:0 0 100%;border-top:1px solid var(--sc-line)}.top .sc-tabs button{flex:1}
 .pin{height:32px}.pin-label,.pin-id{display:none}.pin-name{max-width:110px}
 .top .sc-btn{min-height:32px;padding:0 10px}
 .top .long{display:none}
}
@media (min-width:641px){.top .short{display:none}}
.is-half .crumb{max-width:140px}.is-half .pin-id{display:none}.is-half .pin-label{display:none}
/* Settings menu: projects, chat context, drawer docking, minimize, back to chat */
.menu-wrap{position:relative}
.menu{position:absolute;right:0;top:calc(100% + 6px);z-index:30;min-width:240px;display:flex;flex-direction:column;padding:6px;border-radius:14px;border:1px solid var(--sc-line-2);background:var(--sc-panel);box-shadow:0 18px 50px rgba(0,0,0,.5)}
.menu button{min-height:40px;padding:0 12px;border:none;border-radius:9px;background:transparent;text-align:left;font-size:13px;font-weight:600;color:var(--sc-ink)}
.menu button:hover{background:rgba(155,170,255,.08)}.menu button[aria-checked=true]{color:var(--sc-accent)}
/* Phone: the host's controls cover the top 54px; tabs sit centered under them */
.shell.is-phone.inspector .top{padding-top:54px;flex-wrap:nowrap;justify-content:center;position:relative}
.shell.is-phone.inspector .top .brand,.shell.is-phone.inspector .top .spacer{display:none}
.shell.is-phone.inspector .top .sc-tabs{order:0;flex:0 1 auto;border-top:none}
.shell.is-phone.inspector .top .sc-tabs button{flex:0 1 auto}
.shell.is-phone .pin{display:none}
.shell.is-phone.inspector .menu-wrap{position:absolute;right:6px;bottom:7px}
/* Phone: floating book (chat and details) and map, over the host's send button */
.fab{position:fixed;right:14px;z-index:25;display:flex;flex-direction:column;gap:10px}
.shell:not(.inspector) .fab{position:absolute}
.fab button{width:48px;height:48px;display:grid;place-items:center;padding:0;border-radius:50%;border:1px solid var(--sc-line-2);background:var(--sc-panel);color:var(--sc-ink);box-shadow:0 10px 30px rgba(0,0,0,.45)}
.fab button.is-primary{border:0;background:var(--grad);color:#0b0e14}
/* The graph overlay: snaps up from the bottom, flick the handle down to put it away */
.sheet-scrim{position:fixed;inset:0;z-index:40;background:rgba(2,4,9,.6);display:flex;align-items:flex-end;animation:sheet-fade .16s ease-out}
.sheet{width:100%;height:calc(100% - 64px);display:flex;flex-direction:column;border-radius:20px 20px 0 0;border:1px solid var(--sc-line-2);border-bottom:none;background:var(--bg);overflow:hidden;animation:sheet-up .22s cubic-bezier(.16,1,.3,1);transition:transform .12s}
.sheet-grab{flex:none;position:relative;display:flex;align-items:center;justify-content:space-between;min-height:52px;padding:12px 8px 6px 16px;touch-action:none;cursor:grab}
.sheet-grab > span{position:absolute;left:50%;top:6px;width:40px;height:4px;margin-left:-20px;border-radius:2px;background:rgba(155,170,255,.3)}
.sheet-body{flex:1;min-height:0;display:flex;flex-direction:column}
@keyframes sheet-up{from{transform:translateY(100%)}to{transform:none}}@keyframes sheet-fade{from{opacity:0}to{opacity:1}}

.stage-wrap{position:relative;flex:1;min-height:0;display:flex;flex-direction:column}
.scroll{flex:1;min-height:0;overflow-y:auto;padding:20px 24px 24px;scrollbar-width:thin;scrollbar-color:rgba(155,170,255,.14) transparent}
@media (max-width:640px){.scroll{padding:12px}}
.has-drawer.is-docked .scroll{margin-right:432px}
.sc-empty{display:flex;align-items:center;justify-content:center;gap:8px;padding:40px 16px;color:var(--sc-sub);text-align:center}
.status{font-size:12px;color:var(--sc-sub)}.error{color:var(--sc-bad);font-size:13px;padding:8px 16px 0}

/* Project: the graph stage */
.pg{flex:1;min-height:0;display:flex;flex-direction:column}
.pg-stage{position:relative;flex:1;min-height:220px;overflow:hidden;cursor:grab;user-select:none;touch-action:none;outline:none;
 background-color:#05070b;background-image:radial-gradient(rgba(155,170,255,.07) 1px,transparent 1.4px);background-size:28px 28px}
.pg-stage:focus-visible{box-shadow:inset 0 0 0 2px var(--sc-accent)}
.pg-stage.is-dragging{cursor:grabbing}
.pg-world{position:absolute;left:0;top:0;width:0;height:0;transform-origin:0 0}
.pg-world.is-flying{transition:transform .45s cubic-bezier(.2,.8,.2,1)}
.pg-edges{position:absolute;left:0;top:0;overflow:visible;pointer-events:none}
.pg-edges line{stroke:#8fa3b8;stroke-opacity:.16;stroke-width:calc(1.4px / max(.6,var(--pg-z)));transition:stroke-opacity .25s}
.pg-edges line.is-lit{stroke-opacity:.85;stroke-width:calc(2px / max(.6,var(--pg-z)))}
.pg-edges line.is-faint{stroke-opacity:.05}
.pg-axis{display:none;position:absolute;height:2px;transform:translateY(-1px);border-radius:2px;background:rgba(155,170,255,.12);pointer-events:none}
.pg-axis-seg{position:absolute;height:calc(2px / var(--pg-z));transform:translateY(-50%);border-radius:2px;pointer-events:none}
.pg-axis-title{position:absolute;transform:translate(calc(-100% - 22px / var(--pg-z)),-50%);white-space:nowrap;pointer-events:none;
 font-size:calc(11px / var(--pg-z));font-weight:800;letter-spacing:.16em;text-transform:uppercase;color:#ff9cc8}
.pg-node{position:absolute;left:0;top:0;padding:0;border-radius:50%;border:2px solid var(--c);background:var(--c);color:#ffd6ea;
 display:flex;align-items:center;justify-content:center;overflow:visible;cursor:pointer;font-family:var(--mono);font-size:11px;font-weight:500;
 transition:transform .45s cubic-bezier(.2,.8,.2,1),opacity .25s,box-shadow .2s,filter .2s;animation:pg-appear .4s ease-out}
@keyframes pg-appear{from{opacity:0}}
.pg-node:hover{filter:brightness(1.18)}
.pg-node img{width:100%;height:100%;object-fit:cover;border-radius:50%;display:block;pointer-events:none}
.pg-node.has-img{border-width:3px;background:var(--sc-card)}
.pg-node.is-hub{box-shadow:0 0 0 5px color-mix(in srgb,var(--c) 16%,transparent),0 0 24px color-mix(in srgb,var(--c) 22%,transparent)}
.pg-node.is-chr{background:var(--sc-card);border-color:var(--sc-pink)}
.pg-node.is-chr.has-img{border-width:2px}
.pg-node.is-chr span{pointer-events:none;padding:0 3px;border-radius:4px;background:rgba(6,11,18,.7)}
.pg-node.is-line{border-radius:6px 6px 6px 2px;border-width:1.5px;color:#0b121c;font-family:Georgia,serif;font-size:13px;font-weight:700;line-height:1}
.pg-node.is-context{border-style:dashed;background:transparent}
.pg-node.is-kin{box-shadow:0 0 0 3px #060b12,0 0 0 5px var(--sc-amber)}
.pg-node.is-selected{box-shadow:0 0 0 3px #060b12,0 0 0 6px var(--c)}
.pg-node.is-dim{opacity:.18}
.pg-label{position:absolute;left:0;top:0;white-space:nowrap;pointer-events:none;font-size:calc(12px / var(--pg-k));font-weight:600;color:#c4d2e2;
 text-shadow:0 1px 3px #060b12,0 0 8px #060b12;transition:transform .45s cubic-bezier(.2,.8,.2,1),opacity .25s;animation:pg-appear .4s ease-out}
.pg-label.is-hub{font-size:calc(14px / var(--pg-k));font-weight:800;color:var(--sc-ink)}
.pg-label.is-dim{opacity:.18}
.pg-empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:0 24px;text-align:center;color:var(--sc-sub);pointer-events:none}

.pg-filters{position:absolute;top:14px;left:16px;right:16px;display:flex;flex-wrap:wrap;align-items:center;gap:6px;pointer-events:none}
.pg-filters > *{pointer-events:auto}
.pg-pill{height:34px;display:inline-flex;align-items:stretch;border-radius:999px;overflow:hidden;border:1px solid var(--sc-line-2);background:rgba(11,18,28,.86);backdrop-filter:blur(6px)}
.pg-pill button{display:inline-flex;align-items:center;border:none;background:transparent;color:var(--sc-sub);font-size:12px;font-weight:700}
.pg-pill .pg-pick{gap:8px;padding:0 6px 0 12px}.pg-pill .pg-eye{padding:0 11px 0 7px;color:var(--sc-faint)}
.pg-pill i{width:8px;height:8px;border-radius:50%;background:var(--c)}
.pg-pill:hover{border-color:rgba(155,170,255,.3)}.pg-pill button:hover:not(:disabled){color:var(--sc-ink)}
.pg-pill.is-on{border-color:var(--c);background:rgba(155,170,255,.10)}.pg-pill.is-on .pg-pick{color:var(--sc-ink)}
.pg-pill.is-hidden{border-style:dashed;background:rgba(11,18,28,.6)}
.pg-pill.is-hidden .pg-pick{color:var(--sc-faint);text-decoration:line-through}
.pg-pill.is-hidden i{background:transparent;box-shadow:inset 0 0 0 1.5px var(--c)}
.pg-pill select{border:none;background:transparent;color:var(--sc-ink);font-size:12px;font-weight:700;padding:0 10px 0 4px;cursor:pointer}
.pg-pill label{display:inline-flex;align-items:center;gap:6px;padding-left:12px}
.pg-window{padding:4px 10px;border-radius:999px;border:1px solid var(--sc-line);background:rgba(11,18,28,.86);font-family:var(--mono);font-size:11px;color:var(--sc-sub);white-space:nowrap}
.pg-hud{position:absolute;left:16px;top:50%;transform:translateY(-50%);width:140px;display:flex;flex-direction:column;gap:8px;padding:8px;
 border-radius:16px;border:1px solid rgba(155,170,255,.10);background:rgba(11,18,28,.88);backdrop-filter:blur(6px);box-shadow:0 12px 30px rgba(0,0,0,.35);cursor:default}
.pg-pad{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:2px;padding-bottom:8px;border-bottom:1px solid var(--sc-line)}
.pg-pad button,.pg-zoom button,.pg-icon{height:40px;display:flex;align-items:center;justify-content:center;padding:0;border:none;border-radius:10px;background:transparent;color:var(--sc-sub)}
.pg-pad button:hover,.pg-zoom button:hover,.pg-icon:hover:not(:disabled){background:rgba(155,170,255,.10);color:var(--sc-ink)}
.pg-pad button.is-fit{border:1px solid rgba(185,198,255,.34);background:rgba(185,198,255,.10);color:var(--sc-accent-2)}
.pg-zoom{display:grid;grid-template-columns:40px minmax(0,1fr) 40px;align-items:center}
.pg-zoom span{text-align:center;font-family:var(--mono);font-size:12px}
.pg-hud p{margin:0;padding:0 4px 2px;font-size:11px;line-height:1.45;color:var(--sc-faint)}
.pg-icon{width:40px}.pg-icon:disabled{opacity:.35;cursor:default}

/* The node, event and asset drawer: docked beside the content when wide, over it when narrow */
.pg-overlay{position:absolute;top:16px;right:16px;bottom:16px;width:400px;max-width:calc(100% - 32px);display:flex;flex-direction:column;z-index:4;
 border-radius:16px;border:1px solid var(--sc-line-2);background:var(--sc-panel);box-shadow:0 26px 80px rgba(0,0,0,.55);overflow:hidden;cursor:default;user-select:text;
 animation:pg-in .18s ease-out;touch-action:pan-y}
@keyframes pg-in{from{opacity:0;transform:translateX(12px)}to{opacity:1;transform:none}}
.pg-ov-head{flex:none;display:flex;align-items:flex-start;gap:10px;padding:14px 10px 12px 16px;border-bottom:1px solid var(--sc-line)}
.pg-ov-head > div{flex:1;min-width:0;display:flex;flex-direction:column;gap:8px;padding-top:4px}
.pg-ov-head h2{font-size:20px;line-height:1.22;font-weight:800;letter-spacing:-.01em;overflow-wrap:anywhere}
.pg-ov-head .pg-icon{flex:none}
.pg-ov-badges{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.pg-ov-kind{display:inline-flex;align-items:center;gap:6px;height:24px;padding:0 9px;border-radius:999px;border:1px solid var(--c);color:var(--c);font-size:11px;font-weight:800}
.pg-ov-kind i{width:7px;height:7px;border-radius:50%;background:var(--c)}
.pg-ov-meta{font-family:var(--mono);font-size:11px;color:var(--sc-sub);overflow-wrap:anywhere}
.pg-ov-body{flex:1;min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:16px;display:flex;flex-direction:column;gap:16px;scrollbar-width:thin;scrollbar-color:rgba(155,170,255,.14) transparent}
.pg-ov-body section{display:flex;flex-direction:column;gap:6px}
.pg-ov-body h3{font-size:11px;font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--sc-faint);display:flex;align-items:center;gap:8px}
.pg-ov-body p{color:var(--sc-sub);line-height:1.58}
.pg-ov-body p.pg-lead{font-size:15px;line-height:1.62;color:#dbe6f3;white-space:pre-line}
.pg-ov-foot{flex:none;padding:12px 16px;border-top:1px solid var(--sc-line)}
.pg-kv{display:grid;grid-template-columns:minmax(80px,auto) minmax(0,1fr);gap:6px 12px;font-size:13px}
.pg-kv dt{color:var(--sc-faint)}.pg-kv dd{overflow-wrap:anywhere}.pg-kv dd.mono{font-size:12px}
.pg-media{position:relative;flex:none;aspect-ratio:16/9;border-radius:12px;overflow:hidden;border:1px solid var(--sc-line-2);background:#060b12;display:flex;align-items:center;justify-content:center}
.pg-media img,.pg-media video{width:100%;height:100%;object-fit:cover;display:block;background:#000}
.pg-media audio{width:calc(100% - 24px)}
.pg-media > span.is-empty{position:absolute;inset:10px;display:flex;align-items:center;justify-content:center;padding:16px;text-align:center;border:1px dashed #4a5869;border-radius:8px;color:var(--sc-sub);font-size:13px}
.pg-chips{display:flex;flex-wrap:wrap;gap:6px}
.pg-chip{min-height:34px;padding:6px 12px;display:inline-flex;align-items:center;gap:7px;border-radius:999px;text-align:left;border:1px solid var(--sc-line-2);background:rgba(155,170,255,.03);color:var(--sc-sub);font-size:12.5px;font-weight:600}
.pg-chip i{flex:none;width:7px;height:7px;border-radius:50%;background:var(--c)}
.pg-chip small{font-family:var(--mono);font-size:11px;color:var(--sc-faint)}
.pg-chip:hover{color:var(--sc-ink);border-color:rgba(155,170,255,.34)}
.pg-chip.is-more{border-style:dashed;color:var(--sc-accent-2)}
.pg-tiles{display:flex;flex-wrap:wrap;gap:6px}
.pg-tile{position:relative;width:64px;height:44px;padding:0;border-radius:8px;overflow:hidden;display:flex;align-items:center;justify-content:center;
 border:1px solid rgba(255,126,182,.45);background:var(--sc-card);color:#ffd6ea;font-family:var(--mono);font-size:12px}
.pg-tile img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.pg-tile span{position:relative;padding:1px 5px;border-radius:4px;background:rgba(6,11,18,.78)}
.pg-tile:hover{border-color:var(--sc-pink)}
.pg-tile.is-out{border-style:dashed;background:transparent;color:var(--sc-sub)}
.pg-refs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.pg-ref{display:flex;flex-direction:column;gap:4px;min-width:0;padding:0;border:none;background:transparent;color:var(--sc-ink);text-align:left}
.pg-ref-frame{position:relative;width:100%;aspect-ratio:4/3;border-radius:10px;overflow:hidden;border:1px solid var(--sc-line-2);background:var(--sc-card);display:grid;place-items:center;color:var(--sc-sub);font-size:11px}
.pg-ref-frame img,.pg-ref-frame video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.pg-ref.is-primary .pg-ref-frame{border-color:rgba(185,198,255,.55)}
.pg-ref.is-on .pg-ref-frame{outline:2px solid var(--sc-accent);outline-offset:1px}
.pg-ref-role{position:absolute;top:5px;left:5px;z-index:1;height:18px;padding:0 6px;display:flex;align-items:center;border-radius:5px;background:rgba(6,11,18,.82);font-size:10px;font-weight:700;color:var(--rc,var(--sc-sub))}
.pg-ref-stale{position:absolute;bottom:5px;left:5px;z-index:1;height:18px;padding:0 6px;display:flex;align-items:center;border-radius:5px;background:rgba(6,11,18,.82);font-size:10px;font-weight:700;color:var(--sc-amber)}
.pg-lock{height:18px;margin-left:6px;font-size:10px;vertical-align:middle}
.pg-ref b{font-size:11.5px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pg-ref small{font-family:var(--mono);font-size:10px;color:var(--sc-faint);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pg-point{width:100%;height:42px;display:flex;align-items:center;justify-content:center;gap:8px;border-radius:10px;border:1px solid rgba(185,198,255,.34);background:transparent;color:var(--sc-accent-2);font-size:13px;font-weight:700}
.pg-point:hover{background:rgba(185,198,255,.08)}
.pg-point.is-on{border-color:var(--sc-accent);background:rgba(185,198,255,.16);color:var(--sc-ink)}

/* Project: the CHR timeline bar */
.pg-strip{flex:none;padding:10px 16px 12px;border-top:1px solid var(--sc-line);background:var(--sc-panel);outline:none}
.pg-strip header{display:flex;align-items:center;gap:16px;flex-wrap:wrap;min-height:40px;margin-bottom:8px}
.pg-strip-title{display:flex;align-items:baseline;gap:10px}
.pg-strip h2{font-size:14px;font-weight:800}
.pg-strip-title span{font-family:var(--mono);font-size:12px;color:var(--sc-faint);white-space:nowrap}
.pg-legend{display:flex;gap:14px;flex-wrap:wrap;font-size:11px;color:var(--sc-sub);margin-left:auto}
.pg-legend span{display:flex;align-items:center;gap:6px}
.pg-legend span::before{content:'';width:10px;height:10px;border-radius:3px}
.pg-legend .is-written::before{border:1px solid var(--sc-faint)}.pg-legend .is-frame::before{background:var(--sc-accent)}
.pg-legend .is-rendering::before{background:var(--sc-amber)}.pg-legend .is-clip::before{background:var(--sc-good)}
.pg-pager{display:flex;align-items:center;gap:4px}
/* The scroller: tags above, the solid bar below. The bar stays still; the rails inside slide the events through. */
.pg-scroller{position:relative;overflow:hidden;cursor:grab;user-select:none;touch-action:pan-y;border-radius:10px;outline:none}
.pg-scroller:focus-visible{box-shadow:0 0 0 2px var(--sc-accent)}
.pg-scroller.is-dragging{cursor:grabbing}
.pg-rail{position:absolute;left:0;top:0;bottom:0;width:0;transition:transform .35s cubic-bezier(.2,.8,.2,1);will-change:transform}
.pg-rail.is-tags{position:relative;height:64px}
.pg-slot{position:absolute;top:0;bottom:0;padding:0 4px;box-sizing:border-box}
.pg-bar{position:relative;height:16px;margin-top:8px;border-radius:999px;background:#142132;border:1px solid var(--sc-line-2);overflow:hidden}
.pg-dot{position:absolute;top:50%;width:8px;height:8px;margin:-4px 0 0 -4px;border-radius:50%;background:var(--s)}
.pg-dot.is-kin{box-shadow:0 0 0 2px #142132,0 0 0 3.5px var(--sc-amber)}
.pg-dot.is-selected{box-shadow:0 0 0 2px #142132,0 0 0 3.5px var(--sc-accent)}
.pg-card{position:relative;display:block;width:100%;height:64px;padding:0;overflow:hidden;text-align:left;color:var(--sc-ink);
 border-radius:10px;border:1px solid rgba(155,170,255,.14);background:var(--sc-card);outline:2px solid transparent;outline-offset:1px}
.pg-card:hover{border-color:rgba(155,170,255,.38)}
.pg-card.is-frame{border-color:rgba(185,198,255,.55)}
.pg-card.is-rendering{border-color:rgba(243,191,116,.6);background-image:repeating-linear-gradient(115deg,rgba(243,191,116,.12) 0 14px,transparent 14px 28px);background-size:56px 100%;animation:pg-shim 1.1s linear infinite}
.pg-card.is-clip{border-color:rgba(59,212,160,.6)}
.pg-card.is-selected{border-color:var(--sc-accent);box-shadow:0 0 0 2px rgba(185,198,255,.45)}
.pg-card img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
@keyframes pg-shim{to{background-position:56px 0}}
.pg-card-top{position:absolute;top:6px;left:7px;right:7px;display:flex;align-items:center;justify-content:space-between;gap:6px}
.pg-card-seq{padding:1px 6px;border-radius:5px;background:rgba(6,11,18,.78);font-family:var(--mono);font-size:10.5px;white-space:nowrap}
.pg-card-state{display:inline-flex;align-items:center;gap:4px;padding:1px 7px;border-radius:999px;background:rgba(6,11,18,.78);font-size:10px;font-weight:800;white-space:nowrap;color:var(--sc-sub)}
.pg-card.is-frame .pg-card-state{color:var(--sc-accent-2)}.pg-card.is-rendering .pg-card-state{color:var(--sc-amber)}.pg-card.is-clip .pg-card-state{color:var(--sc-good)}
.pg-card-cap{position:absolute;left:0;right:0;bottom:0;padding:3px 8px;background:rgba(6,11,18,.84);font-size:11px;font-weight:600;color:#dbe6f3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.pg-caption{display:none;margin-top:8px;gap:8px;font-size:12px;line-height:1.35;color:var(--sc-sub);white-space:nowrap;overflow:hidden}
.pg-caption b{font-family:var(--mono);font-weight:500;color:var(--sc-accent-2)}.pg-caption span{overflow:hidden;text-overflow:ellipsis}
.pg-strip-empty{height:64px;display:flex;align-items:center;justify-content:center;padding:0 24px;border:1px dashed #4a5869;border-radius:10px;text-align:center;color:var(--sc-sub);font-size:13px}
/* Narrow: the cards fold into numbered tags and the focused event's line shows under the bar */
.pg-strip.is-compact{padding:8px 12px 10px}
.pg-strip.is-compact header{gap:10px;margin-bottom:6px}
.pg-strip.is-compact .pg-legend{display:none}
.pg-strip.is-compact .pg-rail.is-tags{height:30px}
.pg-strip.is-compact .pg-slot{padding:0 2px}
.pg-strip.is-compact .pg-card{height:30px;border-radius:8px;text-align:center}
.pg-strip.is-compact .pg-card img,.pg-strip.is-compact .pg-card-state,.pg-strip.is-compact .pg-card-cap{display:none}
.pg-strip.is-compact .pg-card-top{position:static;justify-content:center;height:100%}
.pg-strip.is-compact .pg-card-seq{background:transparent;padding:0;font-size:11px}
.pg-strip.is-compact .pg-caption{display:flex}

/* Narrow graph: controls fold into a row along the bottom, the drawer covers the graph */
.pg.is-narrow .pg-hud{top:auto;bottom:12px;left:12px;transform:none;width:auto;flex-direction:row;align-items:center;gap:4px;padding:4px;border-radius:12px}
.pg.is-narrow .pg-hud p,.pg.is-narrow .pg-pad > span,.pg.is-narrow .pg-pad .is-v{display:none}
.pg.is-narrow .pg-pad{display:flex;gap:0;padding:0 4px 0 0;border-bottom:none;border-right:1px solid var(--sc-line)}
.pg.is-narrow .pg-pad button,.pg.is-narrow .pg-zoom button{height:40px;width:36px}
.pg.is-narrow .pg-zoom{grid-template-columns:36px 44px 36px}
.pg.is-narrow .pg-filters{left:12px;right:12px;top:12px}
.pg.is-narrow .pg-axis-title{display:none}
.shell .is-narrow .pg-overlay{top:12px;bottom:12px;left:12px;right:12px;width:auto;max-width:none}

/* Fitted graph: no hand panning; the scope bar and zoom bar set what is in view */
.pg-stage.is-fitted{cursor:default;touch-action:auto}
.pg-stage.is-fitted .pg-node,.pg-stage.is-fitted .pg-label{transition:transform .45s cubic-bezier(.16,1,.3,1),width .3s,height .3s,opacity .25s}
.pg-stage.is-fitted .pg-edges line{transition:all .45s cubic-bezier(.16,1,.3,1)}
.pg-node.is-chr.has-img{padding:0;overflow:hidden}
.pg-node.is-chr.has-img video,.pg-node.is-chr.has-img img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:50%}
.pg-node.is-chr.has-img span{position:absolute;left:50%;bottom:-16px;transform:translateX(-50%);font-size:10px;color:var(--sc-sub)}
.pg-node.is-folded{box-shadow:0 0 0 3px rgba(5,7,11,.9),0 0 0 5px color-mix(in srgb,var(--c) 45%,transparent)}
/* Scope bar: one solid bar for the whole project; drag to move the scope */
.pg-scope{flex:none;display:flex;align-items:center;gap:14px;padding:4px 16px 10px;background:transparent}
.pg-scope{order:2}
.pg-scope-bar{position:relative;flex:1;height:44px;border-radius:999px;background:transparent;cursor:ew-resize;touch-action:none;outline-offset:3px}
.pg-scope-tick{display:none;position:absolute;top:50%;width:4px;height:4px;margin:-2px 0 0 -2px;border-radius:50%;background:var(--s,#aab6dc);opacity:.75;pointer-events:none}
.pg-scope-tick.is-kin{width:6px;height:6px;margin:-3px 0 0 -3px;opacity:1;box-shadow:0 0 0 2px rgba(196,166,255,.6)}
.pg-scope-tick.is-selected{width:8px;height:8px;margin:-4px 0 0 -4px;opacity:1;background:#fff}
.pg-scope-bar::before{content:"";position:absolute;left:0;right:0;top:20px;bottom:20px;border-radius:2px;background:rgba(215,234,255,.16)}
.pg-scope-thumb{position:absolute;top:50%;width:28px;height:28px;margin:-14px 0 0 -14px;border-radius:50%;background:#eff6ff;box-shadow:0 0 12px rgba(141,240,255,.45);pointer-events:none;transition:left .18s cubic-bezier(.16,1,.3,1)}
.pg-scope-window{position:absolute;top:20px;bottom:20px;min-width:4px;border-radius:2px;background:var(--grad);pointer-events:none;transition:left .18s cubic-bezier(.16,1,.3,1),width .18s cubic-bezier(.16,1,.3,1)}
.pg-scope-label{flex:none;font-size:11px;color:var(--sc-sub);white-space:nowrap}
/* Zoom bar on the right of the graph: drag up for more CHR events in view */
.pg-zoombar{position:absolute;right:3px;top:64px;bottom:20px;z-index:3;display:flex;align-items:center}
.pg-zoombar-track{position:relative;width:44px;height:min(280px,100%);border-radius:999px;background:transparent;cursor:ns-resize;touch-action:none;outline-offset:3px}
.pg-zoombar-track::before{content:"";position:absolute;top:0;bottom:0;left:20px;right:20px;border-radius:2px;background:rgba(215,234,255,.16)}
.pg-zoombar-fill{position:absolute;left:20px;right:20px;bottom:0;border-radius:2px;background:var(--grad);pointer-events:none}
.pg-zoombar-thumb{position:absolute;left:50%;width:28px;height:28px;margin-left:-14px;border-radius:50%;background:#eff6ff;pointer-events:none;box-shadow:0 0 12px rgba(141,240,255,.45)}
.has-drawer.is-docked .pg-zoombar,.pg-stage:has(.pg-overlay) .pg-zoombar{right:446px}
.pg.is-narrow .pg-stage:has(.pg-overlay) .pg-zoombar{display:none}
@media (max-width:640px){.pg-scope{padding:8px 12px 12px}.pg-scope-label{display:none}}

/* Video: the viewer fills the space, the cut bar sits along the bottom like the graph's scope bar */
.vt{flex:1;min-height:0;display:flex;flex-direction:column}
.vt-stage{flex:1;min-height:0;overflow-y:auto;padding:16px 20px;display:flex;flex-direction:column;gap:12px;scrollbar-width:thin}
.vt-player{display:flex;justify-content:center;background:#000}
.vt-player video,.vt-player .sc-player-empty{width:100%;max-height:min(62vh,640px);aspect-ratio:16/9;object-fit:contain}
.vt-meta{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.vt-stamp{display:inline-flex;align-items:center;gap:7px;min-height:36px;padding:0 14px;border-radius:999px;border:1px solid var(--sc-line-2);background:var(--sc-panel);color:var(--sc-sub);font-size:13px}
.vt-stamp .mono:first-of-type{color:var(--sc-ink);font-weight:700}
.vt-stamp:hover{border-color:rgba(185,198,255,.45);color:var(--sc-ink)}
.vt-stamp.is-pinned{border:0;background:var(--grad);color:#0b0e14}.vt-stamp.is-pinned .mono,.vt-stamp.is-pinned .faint{color:#0b0e14}
.vt-now{display:flex;align-items:center;gap:8px;min-width:0;flex:1 1 220px}
.vt-now .sub{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.vt-chips{margin-top:-2px}
.vt-cut .pg-scope-bar{cursor:pointer}
.vt-head{position:absolute;top:50%;width:28px;height:28px;margin:-14px 0 0 -14px;border-radius:50%;background:#fff;box-shadow:0 0 0 3px rgba(5,7,11,.85),0 2px 10px rgba(0,0,0,.5);pointer-events:none}
.vt-pin{position:absolute;top:50%;width:20px;height:20px;margin:-10px 0 0 -10px;border-radius:50%;border:2px solid #c4a6ff;box-shadow:0 0 12px rgba(196,166,255,.6);pointer-events:none}
@media (max-width:640px){.vt-stage{padding:12px}.vt-player video,.vt-player .sc-player-empty{max-height:38vh}.vt-now{flex-basis:100%}}

/* Cover stand-in art (desktop studio coverArt.css) */
/* Cover art: the seeded stand-in (CoverStandIn.tsx) and the Media tab's Cover art view (CoverArtTab.tsx). */

/* ---------- stand-in ---------- */
.mw-cover-art { display: block; width: 100%; height: 100%; background: #0b0e14; }
/* Every motion is slow and eased; nothing blinks or jumps. */
.mw-cover-art .mw-drift { animation: mw-cover-drift 54s ease-in-out infinite alternate; }
.mw-cover-art .mw-flow { animation: mw-cover-flow 180s linear infinite; }
.mw-cover-art .mw-twinkle { animation: mw-cover-twinkle 8s ease-in-out infinite; }
.mw-cover-art .mw-breathe { animation: mw-cover-breathe 14s ease-in-out infinite alternate; }
.mw-cover-art .mw-orbit { animation: mw-cover-orbit 120s linear infinite; }
.mw-cover-art .mw-orbit.is-reverse { animation-direction: reverse; }
.mw-cover-art.is-paused * { animation-play-state: paused; }
.mw-cover-art.is-still * { animation: none !important; }
.mw-cover-title { fill: #f4f6ff; font-family: 'Manrope', system-ui, sans-serif; font-weight: 800; letter-spacing: 0.02em; paint-order: stroke; stroke: rgba(11, 14, 20, 0.55); stroke-width: 2px; }

@keyframes mw-cover-drift { from { transform: translate(0, 0); } to { transform: translate(var(--mw-dx, 8px), var(--mw-dy, 4px)); } }
@keyframes mw-cover-flow { from { transform: translateX(0); } to { transform: translateX(-200px); } }
@keyframes mw-cover-twinkle { 0%, 100% { opacity: var(--mw-o, 0.6); } 50% { opacity: calc(var(--mw-o, 0.6) * 0.25); } }
@keyframes mw-cover-breathe { from { opacity: 0.7; } to { opacity: 1; } }
@keyframes mw-cover-orbit { from { stroke-dashoffset: 0; } to { stroke-dashoffset: -100; } }

@media (prefers-reduced-motion: reduce) {
  .mw-cover-art * { animation: none !important; }
}

/* The shelf's poster and feature slots size an <img>; the stand-in fills them the same way. */
.studio-poster > .mw-cover-art { position: absolute; inset: 0; }
svg.studio-feature-poster { display: block; }

/* ---------- Cover art view ---------- */
.sc-cover { display: grid; grid-template-columns: minmax(180px, 300px) minmax(0, 1fr); gap: 28px; align-items: start; }
.sc-cover-frame { position: relative; width: 100%; aspect-ratio: 2 / 3; border-radius: 12px; overflow: hidden; border: 1px solid rgba(215, 234, 255, 0.12);
  background: #0b0e14; box-shadow: 0 24px 50px rgba(0, 0, 0, 0.45); }
.sc-cover-frame > img, .sc-cover-frame > .mw-cover-art { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.sc-cover-frame.is-dropping { outline: 2px dashed var(--sc-accent); outline-offset: 4px; }
.sc-cover-frame .sc-badge { z-index: 1; }
.sc-cover-busy { position: absolute; inset: 0; z-index: 2; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px;
  padding: 16px; background: rgba(6, 9, 14, 0.62); color: var(--sc-ink); font-size: 13px; font-weight: 600; text-align: center; backdrop-filter: blur(2px); }
.sc-cover-busy .sc-cover-bar { width: 70%; height: 3px; border-radius: 3px; background: rgba(215, 234, 255, 0.12); overflow: hidden; }
.sc-cover-busy .sc-cover-bar span { display: block; height: 100%; background: linear-gradient(90deg, #c4a6ff, #b9c6ff, #8df0ff); transition: width 0.6s ease; }
.sc-cover-side { display: flex; flex-direction: column; gap: 18px; min-width: 0; }
.sc-cover-side h2 { font-size: 18px; font-weight: 800; letter-spacing: -0.01em; }
.sc-cover-source { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; color: var(--sc-sub); font-size: 13px; }
.sc-cover-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.sc-cover-hint { color: var(--sc-faint); font-size: 12px; }
.sc-cover-prompt { display: flex; flex-direction: column; gap: 10px; padding: 16px; border: 1px solid var(--sc-line); border-radius: 14px; background: var(--sc-panel); }
.sc-cover-prompt label > span { display: block; margin-bottom: 6px; font-size: 13px; font-weight: 700; }
.sc-cover-prompt textarea { width: 100%; min-height: 84px; resize: vertical; padding: 10px 12px; border: 1px solid var(--sc-line-2); border-radius: 10px; background: #070c13;
  color: var(--sc-ink); font: inherit; font-size: 13px; line-height: 1.5; }
.sc-cover-prompt textarea:focus-visible { outline: 2px solid var(--sc-accent); outline-offset: 1px; }
.sc-cover-check { display: flex; align-items: flex-start; gap: 8px; font-size: 13px; color: var(--sc-ink); cursor: pointer; }
.sc-cover-check input { margin-top: 3px; accent-color: #8df0ff; }
.sc-cover-check input:disabled + span { color: var(--sc-faint); }
.sc-cover-route { font-size: 12px; color: var(--sc-sub); line-height: 1.45; }
.sc-cover-route b { color: var(--sc-ink); font-weight: 700; }
.sc-cover-error { padding: 10px 12px; border-radius: 10px; background: rgba(255, 143, 143, 0.1); color: #ffb3b3; font-size: 13px; }
.sc-cover-earlier { display: flex; flex-direction: column; gap: 10px; }
.sc-cover-earlier h3 { margin: 0; font-size: 13px; font-weight: 700; color: var(--sc-sub); }
.sc-cover-thumbs { display: flex; flex-wrap: wrap; gap: 10px; }
.sc-cover-thumb { position: relative; width: 72px; aspect-ratio: 2 / 3; padding: 0; border: 1px solid rgba(215, 234, 255, 0.12); border-radius: 8px; overflow: hidden; background: #0b0e14; }
.sc-cover-thumb img { display: block; width: 100%; height: 100%; object-fit: cover; }
.sc-cover-thumb:hover { border-color: rgba(215, 234, 255, 0.32); }
.sc-cover-thumb.is-current { border-color: var(--sc-accent); box-shadow: 0 0 0 1px var(--sc-accent); }

@media (max-width: 720px) {
  .sc-cover { grid-template-columns: minmax(0, 1fr); }
  .sc-cover-frame { max-width: 260px; }
}

/* Project library: a streaming-app home — hero, then sideways rows of 2:3 cover tiles */
.lb{flex:1;min-height:0;overflow-y:auto;padding:0 0 160px;display:flex;flex-direction:column;gap:22px;scrollbar-width:thin}
.lb.is-compact{overflow:visible;padding:12px 14px 14px;gap:12px}
.lb-title{font-size:15px;font-weight:800;display:flex;align-items:baseline;gap:8px}.lb-title span{font-family:var(--mono);font-size:11px;font-weight:500;color:var(--sc-faint)}
.lb-pad{padding:0 28px}.lb-pad:empty{display:none}
.lb-working{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:8px 10px 8px 14px;border-radius:12px;border:1px solid rgba(185,198,255,.3);background:rgba(185,198,255,.08);font-size:13px}
.lb-working .sc-btn{min-height:30px}
@media (max-width:640px){.lb-pad{padding:0 16px}}
.lb-hero{position:relative;min-height:300px;display:flex;align-items:flex-end;overflow:hidden;border-bottom:1px solid var(--sc-line)}
.lb-hero-backdrop{position:absolute;inset:0}.lb-hero-backdrop > *{width:100%;height:100%;object-fit:cover;filter:saturate(1.1)}
.lb-hero-scrim{position:absolute;inset:0;background:linear-gradient(90deg,rgba(5,7,11,.96) 0%,rgba(5,7,11,.75) 45%,rgba(5,7,11,.25) 100%),linear-gradient(0deg,#05070b 0%,transparent 45%)}
.lb-hero-inner{position:relative;width:100%;display:flex;align-items:flex-end;justify-content:space-between;gap:24px;padding:28px 28px 26px}
.lb-hero-text{display:flex;flex-direction:column;gap:10px;max-width:560px}
.lb-kicker{font-size:11px;font-weight:800;letter-spacing:.14em;text-transform:uppercase;background:var(--grad);-webkit-background-clip:text;background-clip:text;color:transparent}
.lb-hero h1{font-size:clamp(28px,4vw,44px);line-height:1.05;font-weight:800;letter-spacing:-.02em}
.lb-hero-actions{display:flex;align-items:center;gap:14px;flex-wrap:wrap;margin-top:6px}
.lb-play{min-height:44px;padding:0 22px;font-size:14px}
.lb-hint{font-size:12px}
.lb-hero-poster{flex:none;width:150px;aspect-ratio:2/3;border-radius:10px;overflow:hidden;box-shadow:0 24px 50px rgba(0,0,0,.6),0 0 0 1px rgba(185,198,255,.18)}
.lb-hero-poster > *{display:block;width:100%;height:100%;object-fit:cover}
.lb-tools{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:0 28px}
.lb-search{flex:1 1 220px;display:flex;align-items:center;gap:8px;height:40px;padding:0 12px;border:1px solid var(--sc-line-2);border-radius:999px;background:var(--sc-panel);color:var(--sc-sub)}
.lb-search input{flex:1;min-width:0;height:38px;border:0;background:transparent;outline:none;font-size:13px}
.lb-sort select{height:40px;padding:0 12px;border:1px solid var(--sc-line-2);border-radius:999px;background:var(--sc-panel);color:var(--sc-ink);font-size:13px;font-weight:600}
.lb-make{display:flex;align-items:flex-end;gap:8px;flex-wrap:wrap;padding:0 28px}.lb-make .field{flex:1 1 220px}
.lb.is-compact .lb-make{padding:0}
.lb-row{display:flex;flex-direction:column;gap:6px}
.lb-row h2{padding:0 28px;font-size:17px;font-weight:800;display:flex;align-items:baseline;gap:8px}
.lb-row h2 span{font-family:var(--mono);font-size:11px;font-weight:500;color:var(--sc-faint)}
.lb-scroll{display:flex;gap:16px;overflow-x:auto;padding:10px 28px 8px;scroll-snap-type:x proximity;scrollbar-width:none;overscroll-behavior-x:contain}
.lb-scroll::-webkit-scrollbar{display:none}
.lb.is-compact .lb-scroll{padding:4px 2px 6px;gap:12px}
.lb-item{flex:none;width:150px;scroll-snap-align:start;display:flex;flex-direction:column}
.lb.is-compact .lb-item{width:118px}
.lb-tile{position:relative;width:100%;aspect-ratio:2/3;padding:0;border:0;border-radius:10px;overflow:hidden;background:var(--sc-panel);box-shadow:0 14px 26px rgba(0,0,0,.5),0 0 0 1px rgba(185,198,255,.12);transition:transform .3s cubic-bezier(.16,1,.3,1),box-shadow .3s}
.lb-tile > img,.lb-tile > svg{display:block;width:100%;height:100%;object-fit:cover}
.lb-tile:hover,.lb-tile:focus-visible{transform:translateY(-6px) scale(1.03);box-shadow:0 22px 36px rgba(0,0,0,.6),0 0 0 2px #b9c6ff}
.lb-badge{position:absolute;top:8px;left:8px;height:22px;padding:0 8px;display:flex;align-items:center;border-radius:6px;background:var(--grad);color:#0b0e14;font-size:10.5px;font-weight:800}
.lb-new{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;border:1.5px dashed rgba(185,198,255,.3);background:rgba(10,14,25,.7);box-shadow:none;color:var(--sc-sub);font-size:13px;font-weight:700}
.lb-new span{width:46px;height:46px;border-radius:50%;display:grid;place-items:center;background:var(--grad);color:#0b0e14}
.lb-caption{display:flex;align-items:flex-start;gap:4px;margin-top:9px}
.lb-caption > div:first-child{flex:1;min-width:0;display:flex;flex-direction:column;line-height:1.3}
.lb-caption strong{font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lb-caption span{font-size:11px;color:var(--sc-faint)}
.lb-more{position:relative}.lb-more .round{width:26px;height:26px}
.lb-menu{right:0;left:auto;min-width:190px}
.lb-menu-empty{padding:10px 12px;font-size:12px;color:var(--sc-faint)}
.lb-empty{padding:0 28px;font-size:13px}
@media (max-width:640px){.lb-hero{min-height:240px}.lb-hero-inner{padding:20px 16px}.lb-hero-poster{display:none}.lb-tools,.lb-make,.lb-row h2,.lb-empty{padding-left:16px;padding-right:16px}.lb-scroll{padding:8px 16px}.lb-item{width:124px}}

.pg-node.is-chr.has-clip{overflow:hidden}
.pg-node.is-chr.has-clip video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:50%;opacity:0;transition:opacity .3s}
.pg-node.is-chr.has-clip video.is-ready{opacity:1}
.pg-node.is-chr.has-clip span{position:relative;z-index:1;text-shadow:0 1px 4px #05070b}
/* Back to projects, the inline graph card and the change bar */
.lb-back{min-height:30px;padding:0 10px 0 6px;gap:2px}
.shell.is-phone.inspector .lb-back{position:absolute;left:6px;bottom:7px;width:40px;min-height:34px;padding:0;justify-content:center}
.shell.is-phone .lb-back span{display:none}
.inline-graph{height:400px;margin:4px -14px 0;display:flex;flex-direction:column;border-top:1px solid var(--sc-line);border-bottom:1px solid var(--sc-line)}
.inline-graph .pg{flex:1;min-height:0}
.diff-bar{display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding:8px 10px;border-radius:12px;border:1px solid var(--sc-line-2);background:var(--sc-panel);font-size:12.5px;font-weight:700}
.diff-bar .is-added{color:#3bd4a0}.diff-bar .is-changed{color:#f3bf74}.diff-bar .is-removed{color:#ff7c7c}
.diff-bar .sc-btn{min-height:30px}
.diff-wrap{flex:none;padding:10px 16px 0}
.pg-node.is-added{box-shadow:0 0 0 3px rgba(5,7,11,.9),0 0 0 6px #3bd4a0,0 0 18px rgba(59,212,160,.6)}
.pg-node.is-changed{box-shadow:0 0 0 3px rgba(5,7,11,.9),0 0 0 6px #f3bf74,0 0 18px rgba(243,191,116,.55)}

/* In the chat: the graph floats on the conversation — no frame, fill, border or grid */
html.is-bare,html.is-bare body{background:transparent}
html.is-bare .shell{background:transparent}
.inline-bare{display:flex;flex-direction:column;gap:6px;padding:2px 0 0}
html.is-bare .lb.is-compact{padding:2px 6px 6px}
html.is-bare .lb-working{border:0;background:transparent;padding:0}
html.is-bare .lb-tile{box-shadow:0 10px 22px rgba(0,0,0,.35)}
html.is-bare .lb-new{background:transparent}
.inline-top{display:flex;align-items:center;gap:10px;padding:0 4px;font-size:13px}
.inline-top b{font-weight:800;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.inline-link{display:inline-flex;align-items:center;gap:4px;min-height:32px;padding:0 6px;border:0;border-radius:8px;background:transparent;color:var(--sc-sub);font-size:12.5px;font-weight:700}
.inline-link:hover{color:var(--sc-ink);background:rgba(155,170,255,.08)}
.inline-empty{padding:4px 6px;font-size:13px}
.inline-bare .inline-graph{height:420px;margin:0;border:0}
.inline-bare .diff-bar{border:0;background:transparent;padding:2px 6px}
.pg.is-bare .pg-stage{background:transparent;background-image:none}
.pg.is-bare .pg-scope{background:transparent;border-top:0;padding-top:4px}
.pg.is-bare .pg-label{text-shadow:none}
.pg.is-bare .pg-scope-bar::before,.pg.is-bare .pg-zoombar-track::before{background:rgba(155,170,255,.14)}
.pg.is-bare .pg-node.is-chr:not(.has-img){background:transparent}
html.is-bare .lb,html.is-bare .lb-scroll,html.is-bare .inline-graph,html.is-bare .pg,html.is-bare .pg-filters{background:transparent;border:0;box-shadow:none}
html.is-bare .pg-pill{background:transparent;backdrop-filter:none}
html.is-bare .lb-tile{box-shadow:none}
/* Light chat: same layout, darker ink, tracks and thumbs that read on white */
html.is-light{color-scheme:light;--sc-ink:#0d1622;--sc-sub:#4a5a70;--sc-faint:#6b7a90;--sc-line:rgba(13,22,34,.10);--sc-line-2:rgba(13,22,34,.18);--sc-panel:transparent;--sc-card:#f2f5fa;--sc-accent:#5b4fd6;--sc-accent-2:#0f9fc4;--grad:linear-gradient(110deg,#7b5cff,#5b7cff 55%,#14b3d9)}
html.is-light body{color:var(--sc-ink)}
html.is-light .pg-scope-bar::before,html.is-light .pg-zoombar-track::before{background:rgba(13,22,34,.14)}
html.is-light .pg-scope-thumb,html.is-light .pg-zoombar-thumb,html.is-light .vt-head{background:#0d1622;box-shadow:0 0 10px rgba(91,79,214,.35)}
html.is-light .pg-pill{border-color:var(--sc-line-2)}
html.is-light .pg-node.has-img,html.is-light .pg-node.is-chr{background:var(--sc-card)}
html.is-light .pg-node.is-added,html.is-light .pg-node.is-changed{--ring:#fff}

/* Media */
.sc-stack{display:flex;flex-direction:column;gap:18px}
.sc-toolbar{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.sc-segment{align-self:flex-start;display:flex;gap:2px;padding:3px;border:1px solid rgba(155,170,255,.10);border-radius:11px;background:var(--sc-panel);max-width:100%;overflow-x:auto;scrollbar-width:none}
.sc-segment button{height:32px;padding:0 14px;border:none;border-radius:8px;background:transparent;color:var(--sc-sub);font-size:13px;font-weight:700;white-space:nowrap}
.sc-segment button[aria-selected=true]{background:rgba(185,198,255,.14);color:var(--sc-ink)}
.sc-segment button span,.sc-pills button span{opacity:.6;font-weight:600}
.sc-pills{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.sc-pills button{height:32px;padding:0 12px;border:1px solid var(--sc-line-2);border-radius:999px;background:transparent;color:var(--sc-sub);font-size:12px;font-weight:700}
.sc-pills button[aria-pressed=true]{border-color:rgba(185,198,255,.45);background:rgba(185,198,255,.12);color:var(--sc-ink)}
.sc-pills hr{width:1px;height:20px;border:none;background:var(--sc-line-2);margin:0 6px}
.sc-group{display:flex;flex-direction:column;gap:10px}
.sc-eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--sc-faint);font-weight:700}
.sc-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:12px}
@media (max-width:480px){.sc-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}}
.sc-entity{display:flex;flex-direction:column;padding:0;border:1px solid rgba(155,170,255,.10);border-radius:14px;background:var(--sc-panel);color:var(--sc-ink);text-align:left;overflow:hidden;outline:2px solid transparent;outline-offset:2px;min-width:0}
.sc-entity:hover{border-color:rgba(155,170,255,.24)}
.sc-entity[aria-pressed=true]{border-color:var(--sc-accent);outline-color:var(--sc-accent)}
.sc-entity-media{position:relative;display:grid;place-items:center;width:100%;aspect-ratio:16/9;background:var(--sc-card);color:var(--sc-sub);font-size:12px;font-weight:600}
.sc-entity-media img,.sc-entity-media video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
.sc-badge{position:absolute;top:8px;left:8px;z-index:1;height:22px;padding:0 8px;display:flex;align-items:center;border-radius:6px;background:rgba(6,11,18,.82);color:var(--sc-sub);font-size:11px;font-weight:700}
.sc-badge.is-yours{color:var(--sc-amber)}
.sc-entity .sc-entity-media .sc-tag{position:absolute;top:8px;right:8px;z-index:1;background:rgba(6,11,18,.82)}
.sc-entity-text{display:flex;flex-direction:column;gap:6px;padding:10px 12px 12px;min-width:0}
.sc-entity-text b{font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sc-links{display:flex;gap:6px;flex-wrap:wrap;min-height:22px}
.sc-link{height:22px;padding:0 8px;display:inline-flex;align-items:center;gap:6px;border-radius:6px;background:rgba(155,170,255,.06);color:var(--sc-sub);font-size:11px;font-weight:700;white-space:nowrap;max-width:100%;overflow:hidden;text-overflow:ellipsis}
.sc-link i{flex:none;width:6px;height:6px;border-radius:50%;background:var(--c)}
.sc-link.is-stale{color:var(--sc-amber)}
.sc-when{font-family:var(--mono);font-size:11px;color:var(--sc-faint)}
.sc-tag{height:22px;padding:0 8px;display:inline-flex;align-items:center;gap:4px;border-radius:6px;background:rgba(155,170,255,.08);color:var(--sc-sub);font-size:11px;font-weight:700;white-space:nowrap}
.sc-tag.is-good{background:rgba(59,212,160,.14);color:var(--sc-good)}
.sc-tag.is-accent{background:rgba(185,198,255,.12);color:var(--sc-accent-2)}
.sc-tag.is-amber{background:rgba(243,191,116,.14);color:var(--sc-amber)}
.sc-tag.is-bad{background:rgba(255,124,124,.14);color:var(--sc-bad)}
.sc-wave-icon{width:60%;height:40%;color:var(--sc-amber)}

/* Video */
.sc-player{position:relative;flex:none;border-radius:14px;overflow:hidden;border:1px solid rgba(155,170,255,.10);background:#000}
.sc-player video{display:block;width:100%;aspect-ratio:16/9;max-height:400px;background:#000}
.sc-player-empty{position:relative;aspect-ratio:16/9;max-height:400px;width:100%;display:flex;align-items:center;justify-content:center}
.sc-player-empty img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;opacity:.4}
.sc-player-empty span{position:relative;display:flex;align-items:center;gap:8px;color:var(--sc-sub);font-weight:600}
.sc-player-bar{display:flex;align-items:center;gap:12px;padding:8px 14px;background:rgba(4,7,12,.92);font-size:12px;flex-wrap:wrap}
.sc-player-bar .sc-btn{min-height:30px;border-color:rgba(255,255,255,.18)}
.sc-card{padding:16px;border:1px solid var(--sc-line);border-radius:14px;background:var(--sc-panel);display:flex;flex-direction:column;gap:10px}
.sc-tracks{padding:12px 14px 14px;gap:8px}
.sc-track{display:flex;align-items:center;gap:10px}
.sc-track > span:first-child{flex:none;width:28px}
.sc-ticks{flex:1;display:flex;justify-content:space-between;font-size:10px;color:var(--sc-faint);font-family:var(--mono)}
.sc-track-body{position:relative;display:flex;flex-direction:column;gap:6px}
.sc-track-id{font-family:var(--mono);font-size:11px;font-weight:500;color:var(--sc-accent)}
.sc-clips{flex:1;display:flex;gap:2px;height:46px;min-width:0}
.sc-clip{position:relative;min-width:0;height:100%;padding:0;border-radius:5px;border:1px solid #33404f;background:transparent;overflow:hidden;outline:2px solid transparent;outline-offset:1px}
.sc-clip img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.sc-clip span{position:absolute;left:5px;bottom:3px;font-family:var(--mono);font-size:10px;font-weight:500;color:var(--sc-ink);text-shadow:0 1px 2px #000}
.sc-clip.is-clip{border-color:rgba(59,212,160,.6);background:#000}
.sc-clip.is-rendering{border-color:rgba(185,198,255,.55)}
.sc-clip.is-frame{border-color:rgba(243,191,116,.55);background:var(--sc-card)}
.sc-clip.is-frame img{opacity:.45}
.sc-clip.is-written{border-style:dashed}
.sc-clip.is-selected{outline-color:var(--sc-accent)}
.sc-stripe{background-image:repeating-linear-gradient(135deg,rgba(185,198,255,.30) 0 6px,rgba(185,198,255,.10) 6px 12px);background-size:24px 24px;animation:sc-stripe 1s linear infinite}
@keyframes sc-stripe{to{background-position:24px 0}}
.sc-playhead{position:absolute;top:-4px;bottom:-4px;width:2px;border-radius:2px;background:var(--sc-ink);box-shadow:0 0 8px rgba(255,255,255,.5);pointer-events:none;transition:left .25s linear}
.sc-clip-info{display:flex;align-items:center;gap:14px;flex-wrap:wrap;padding:12px 14px;border:1px solid var(--sc-line);border-radius:14px;background:var(--sc-panel)}
.sc-clip-info .info{flex:1;min-width:200px;display:flex;flex-direction:column;gap:2px}
.sc-clip-info .row{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.legend{display:flex;gap:14px;flex-wrap:wrap;padding-left:38px;font-size:11px;color:var(--sc-sub)}
.legend span{display:flex;align-items:center;gap:6px}.legend i{width:10px;height:10px;border-radius:3px;border:1px solid}

/* In the chat, and the project list */
.body{padding:14px;flex:1;min-height:0}
.inline{display:flex;flex-direction:column;gap:12px}
.stats{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:13px;color:var(--sc-sub)}.stats b{color:var(--sc-ink);font-size:15px}
.strip{display:flex;gap:10px;overflow-x:auto;padding-bottom:4px;scroll-snap-type:x mandatory;scrollbar-width:thin}
.thumb{flex:none;width:132px;padding:4px;border-radius:12px;border:1px solid var(--c);background:var(--sc-card);display:flex;flex-direction:column;gap:6px;scroll-snap-align:start;color:var(--sc-ink);text-align:left}
.thumb .frame{height:84px;border-radius:8px;overflow:hidden;background:#162238;display:grid;place-items:center}
.thumb .frame img,.thumb .frame video{width:100%;height:100%;object-fit:cover;display:block}
.thumb .label{display:flex;align-items:center;gap:7px;font-size:12px;font-weight:600;padding:0 4px 2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.views{display:flex;gap:8px;flex-wrap:wrap}
.views button{min-height:40px;padding:0 16px;border-radius:10px;border:1px solid rgba(155,170,255,.14);background:var(--sc-panel);font-size:13px;font-weight:700}
.views button:hover{border-color:var(--sc-accent)}
.list{display:flex;flex-direction:column;gap:6px}
.list button{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:44px;padding:0 14px;border-radius:10px;border:1px solid var(--sc-line-2);background:var(--sc-panel);text-align:left;font-weight:600}
.list button:hover{border-color:var(--sc-accent)}.list small{color:var(--sc-faint);font-weight:500}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
label.field{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--sc-sub)}
input[type=text]{min-height:40px;border-radius:10px;border:1px solid var(--sc-line-2);background:var(--sc-panel);padding:0 10px}
@media (prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}
`;
