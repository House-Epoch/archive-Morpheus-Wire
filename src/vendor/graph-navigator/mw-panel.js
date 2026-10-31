// MW patch (panel-lead, 2026-10-28, Nik): the navigator's single details panel (the slide-out).
// Top to bottom: picture (identity reference first), identity (name, other names, connections, time points),
// media by priority, time points (their picture, else their label; each opens that time point), dialogue per time
// point as script blocks; then where each name appears with its source text, areas, disguises, looks, details and
// links that open another node. Client words only: no ids, no build notes. Identity groups and source text come from
// the host (opts.identityOf, opts.sourceLines); without them the panel still shows everything the graph itself holds.

const TP = "TIME_POINT";
const KINDS = { CAST: "Character", CHARACTER: "Character", LOCATION: "Location", PROP: "Prop", TIME_OF_DAY: "Time of day", DIALOGUE: "Dialogue", ACTION: "Action", WARDROBE: "Wardrobe", INFORMATION: "Information" };
const PLURAL = { Character: "Characters", Location: "Locations", Prop: "Props", Action: "Actions", Event: "Events", Arc: "Arcs", Motif: "Motifs", Goal: "Goals" };
const TILES = 6, SCRIPTS = 3, LINKS = 12, CHIPS = 16, SOURCE = 3, MEDIA = 6;
const isNote = (n) => /(^|\.)(note|notes|tp_?note|time_?point_?note|explore_note)$/i.test(n?.type || "") || /^time_?point_?\d+\s+notes?$/i.test(String(n?.label ?? "").trim());
const isDialogue = (t) => /(^|\.)dialogue$/i.test(t || "");
const isCast = (t) => /(^|\.)(cast|character)$/i.test(t || "");
const isPlace = (t) => /(^|\.)(location|place|setting)$/i.test(t || "");
// Props that are build notes, ids, media or links already shown elsewhere.
const QUIET = /^(notes?|unresolved|source_span|confidence|binding.*|evidence|provenance|version|stale|cast|props|location|action|dialogue|time_of_day|also known as|identities|parent)$/i;
const ID_LIKE = /^[a-z][a-z0-9]*(_[a-z0-9]+)+$/;
const hiddenProp = (k, v) => /(^|_)(media|ids?)($|_)/i.test(k) || JSON.stringify(v ?? null).includes("media_id");

export const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;" })[c]);

export function kindOf(type) {
  if (type === TP) return "Time point";
  const t = String(type || "").replace(/^L[1-6]\./, "");
  const k = KINDS[t.toUpperCase()];
  if (k) return k;
  const w = (t.split(".").pop() || t).replace(/_/g, " ").toLowerCase();
  return w.charAt(0).toUpperCase() + w.slice(1);
}
const plural = (kind, n) => (n === 1 ? kind : PLURAL[kind] ?? kind);
const initials = (label) => String(label || "?").replace(/\([^)]*\)/g, " ").split(/[\s/-]+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).slice(0, 2).map((w) => w.match(/[\p{L}\p{N}]/u)[0].toUpperCase()).join("") || "?";
const thumbOf = (n) => n?.thumbnail_url || n?.media?.find((m) => m.thumbnail_url)?.thumbnail_url || "";
const tpNo = (n) => (n?.timeIndex ?? 0) + 1;
const cap = (t) => t.charAt(0).toUpperCase() + t.slice(1);
const LEGEND = '<span class="mwp-legend"><i></i>In view</span>';
/** A label that is only an id ("time_point_0041") is never shown: empty for a time point, the kind otherwise. */
const nameOf = (n) => { const l = String(n?.label ?? "").trim(); return !l || l === n?.id || ID_LIKE.test(l) ? (n?.type === TP ? "" : kindOf(n?.type)) : l; };
const idOf = (x) => (typeof x === "object" && x ? x.id : x);

/** Every link of every node with its kind (the navigator's adjacency has no kinds). Rebuilt when the links change. */
function linkIndex(nav) {
  if (nav.mwpLinks && nav.mwpLinks.of === nav.links) return nav.mwpLinks.map;
  const map = new Map();
  const add = (a, b, kind, out) => { let l = map.get(a); if (!l) map.set(a, (l = [])); l.push({ id: b, kind: kind || "", out }); };
  for (const l of nav.links ?? []) {
    const s = idOf(l.source), t = idOf(l.target);
    add(s, t, l.kind, true); add(t, s, l.kind, false);
  }
  nav.mwpLinks = { of: nav.links, map };
  return map;
}
const linksOf = (nav, id) => linkIndex(nav).get(id) ?? [];

/** Media in priority order: identity references (base look first), profile references, then the rest. */
function rankMedia(e) {
  const media = (e.media ?? []).filter((m) => m && m.thumbnail_url);
  const ids = Array.isArray(e.props?.identities) ? e.props.identities : [];
  const refs = [...ids.filter((i) => i?.is_base), ...ids.filter((i) => !i?.is_base)].flatMap((i) => [i?.sheet_media_id, i?.icon_media_id]).filter(Boolean);
  const rank = (m) => {
    const r = refs.indexOf(m.media_id);
    return r >= 0 ? r : m.section === "profile" ? refs.length : refs.length + 1;
  };
  return media.map((m, i) => [m, rank(m), i]).sort((a, b) => a[1] - b[1] || a[2] - b[2]).map(([m, r]) => ({ ...m, reference: r <= refs.length }));
}

function section(title, n, body, label = title, extra = "") {
  return `<section class="mwp-sec" aria-label="${esc(label)}"><h4 class="mwp-h">${esc(title)}${n == null ? "" : `<span class="mwp-n">${n}</span>`}${extra}</h4>${body}</section>`;
}
const more = (key, open, total, shown, word = "Show all") => (total > shown ? `<button type="button" class="mwp-more" data-mwp-act="toggle" data-key="${esc(key)}">${open ? "Show less" : `${word} ${total}`}</button>` : "");

// ---- dialogue -------------------------------------------------------------------------------------------------

/** "55. EVAN (V.O.) I'd never seen…" → { n: 55, who: "EVAN (V.O.)", text }. The time point's own lines settle the cut. */
function splitLine(label, known) {
  const m = String(label || "").match(/^(\d+)\.\s*(.*)$/s), n = m ? Number(m[1]) : Infinity, rest = (m ? m[2] : String(label || "")).trim();
  for (const t of known) {
    const head = t.trim().slice(0, 24), at = head ? rest.indexOf(head) : -1;
    if (at > 0) return { n, who: rest.slice(0, at).trim(), text: t.trim() };
  }
  const w = rest.match(/^((?:[A-Z][A-Z0-9'’.\-]*|\([^)]*\))(?:\s+(?:[A-Z][A-Z0-9'’.\-]+|\([^)]*\)))*)\s+(\S.*)$/s);
  return w ? { n, who: w[1], text: w[2] } : { n, who: "", text: rest };
}
/** The lines of one time point, in script order, each with its speaker and whether the open node said it. */
function linesOf(nav, tp, self) {
  const raw = tp?.props?.dialogue, known = (Array.isArray(raw) ? raw : typeof raw === "string" && raw ? [raw] : []).map((x) => (x && typeof x === "object" ? String(x.text ?? x.line ?? "") : String(x ?? "")));
  const nodes = linksOf(nav, tp.id).filter((l) => l.kind === "time_point").map((l) => nav.nodes.get(l.id)).filter((d) => d && isDialogue(d.type));
  if (nodes.length) {
    return nodes.map((d) => {
      const line = splitLine(d.label, known), by = linksOf(nav, d.id).filter((l) => l.kind === "spoken_by" && l.out).map((l) => l.id);
      return { ...line, who: line.who || nameOf(nav.nodes.get(by[0])).toUpperCase(), mine: !!self && by.includes(self) };
    }).filter((l) => l.text).sort((a, b) => a.n - b.n);
  }
  return known.filter((t) => t.trim()).map((text) => ({ who: "", text, mine: false }));
}
function scriptBlock(nav, tp, self) {
  const lines = linesOf(nav, tp, self);
  if (!lines.length) return "";
  return `<article class="mwp-script">
    <button type="button" class="mwp-script-tp${nav.inWindow(tp.timeIndex) ? " is-inview" : ""}" data-node="${esc(tp.id)}">Time point ${tpNo(tp)}</button>
    ${lines.map((l) => `<div class="mwp-line${l.mine ? " is-self" : ""}">${l.who ? `<span class="mwp-who">${esc(l.who)}</span>` : ""}<p>${esc(l.text)}</p></div>`).join("")}
  </article>`;
}
/** The time points whose dialogue belongs on this node's panel: what a character says, else every spoken time point it touches. */
function spokenTps(nav, e, tps) {
  if (e.type === TP) return linesOf(nav, e).length ? [e] : [];
  if (isCast(e.type)) {
    const out = new Map();
    for (const l of linksOf(nav, e.id)) {
      if (l.kind !== "spoken_by" || l.out) continue;
      for (const t of linksOf(nav, l.id)) {
        const n = t.kind === "time_point" && nav.nodes.get(t.id);
        if (n && n.type === TP) out.set(n.id, n);
      }
    }
    if (out.size) return [...out.values()].sort((a, b) => a.timeIndex - b.timeIndex);
  }
  return tps.filter((t) => linesOf(nav, t).length);
}

// ---- source text ----------------------------------------------------------------------------------------------

function chips(nav, ids, key) {
  const tps = ids.map((id) => nav.nodes.get(id)).filter((n) => n && n.type === TP).sort((a, b) => a.timeIndex - b.timeIndex);
  const open = nav.mwpOpen.has(key), list = open ? tps : tps.slice(0, CHIPS);
  return `<div class="mwp-chips">${list.map((t) => `<button type="button" class="mwp-chip${nav.inWindow(t.timeIndex) ? " is-inview" : ""}" data-node="${esc(t.id)}" aria-label="Time point ${tpNo(t)}">${tpNo(t)}</button>`).join("")}${more(key, open, tps.length, CHIPS, "All")}</div>`;
}
/** Slices are cut at a fixed word count: an ellipsis marks a cut start or end. */
function passage(parts) {
  const t = parts.map((x) => x.trim()).filter(Boolean).join(" ");
  return (/^[A-Z"'“‘(\d]/.test(t) ? "" : "…") + t + (/[.!?"'”’):]$/.test(t) ? "" : "…");
}
function fetchLines(nav, ids) {
  const want = ids.filter((id) => !nav.mwpLines.has(id) && !nav.mwpWait.has(id));
  if (!want.length || typeof nav.opts?.sourceLines !== "function") return;
  for (const id of want) nav.mwpWait.add(id);
  nav.mwpFailed = false;
  // Rendering runs after this panel's markup is in place; the answer re-renders it.
  queueMicrotask(() => Promise.resolve(nav.opts.sourceLines(want))
    .then((got) => { for (const id of want) nav.mwpLines.set(id, typeof got?.[id] === "string" ? got[id] : ""); })
    .catch((err) => { nav.mwpFailed = true; console.warn("source text", err); })
    .finally(() => { for (const id of want) nav.mwpWait.delete(id); nav.renderDetail(); }));
}
/** The verbatim source behind one name: consecutive time points read as one passage. */
function sourceText(nav, key, ids) {
  const tps = ids.map((id) => nav.nodes.get(id)).filter((n) => n && n.type === TP).sort((a, b) => a.timeIndex - b.timeIndex);
  if (!tps.length || typeof nav.opts?.sourceLines !== "function") return "";
  const sk = "src:" + key, ak = "srcall:" + key, open = nav.mwpOpen.has(sk);
  const toggle = `<button type="button" class="mwp-src-toggle" data-mwp-act="toggle" data-key="${esc(sk)}" aria-expanded="${open}">${open ? "Hide script" : "Show script"}</button>`;
  if (!open) return toggle;
  const list = nav.mwpOpen.has(ak) ? tps : tps.slice(0, SOURCE);
  fetchLines(nav, list.map((t) => t.id));
  const have = list.filter((t) => nav.mwpLines.get(t.id));
  const groups = [];
  for (const t of have) {
    const last = groups[groups.length - 1];
    if (last && t.timeIndex === last[last.length - 1].timeIndex + 1) last.push(t); else groups.push([t]);
  }
  const waiting = list.some((t) => nav.mwpWait.has(t.id) || !nav.mwpLines.has(t.id));
  const body = groups.length ? `<ul class="mwp-src">${groups.map((g) => `<li><button type="button" class="mwp-src-tp" data-node="${esc(g[0].id)}">${g.length > 1 ? `${tpNo(g[0])}–${tpNo(g[g.length - 1])}` : tpNo(g[0])}</button>${esc(passage(g.map((t) => nav.mwpLines.get(t.id))))}</li>`).join("")}</ul>`
    : waiting ? `<p class="mwp-quiet" role="status">Loading…</p>` : nav.mwpFailed ? `<p class="mwp-quiet" role="alert">The script could not be loaded.</p>` : `<p class="mwp-quiet">No script text.</p>`;
  return toggle + body + more(ak, nav.mwpOpen.has(ak), tps.length, SOURCE);
}
function nameRow(nav, key, label, ids, showLabel) {
  return `<div class="mwp-name">${showLabel ? `<div class="mwp-name-head"><strong>${esc(label)}</strong></div>` : ""}<p class="mwp-cap">Appears in</p>${chips(nav, ids, "chips:" + key)}${sourceText(nav, key, ids)}</div>`;
}
const nodeButton = (nav, id) => {
  const n = nav.nodes.get(id);
  return n ? `<button type="button" class="mwp-link" data-node="${esc(n.id)}">${esc(nameOf(n))}</button>` : "";
};

/** Short plain props (never notes, ids, media or links shown elsewhere). */
function details(e) {
  const out = [];
  for (const [k, v] of Object.entries(e.props ?? {})) {
    if (v == null || v === "" || k.startsWith("_") || QUIET.test(k) || hiddenProp(k, v)) continue;
    const vals = (Array.isArray(v) ? v : [v]).filter((x) => ["string", "number", "boolean"].includes(typeof x)).map(String).filter((x) => x && !ID_LIKE.test(x));
    const text = vals.join(", ");
    if (!text || text.length > 240) continue;
    out.push(`<div class="mwp-kv"><dt>${esc(k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()))}</dt><dd>${esc(text)}</dd></div>`);
  }
  return out.length ? section("Details", null, `<dl class="mwp-dl">${out.join("")}</dl>`) : "";
}

/** The provenance badge next to the kind: evidence (stated in the source) or inferred (a reading the model made). Empty when the node has none. */
const provenanceTag = (e) => {
  const p = e.props?.provenance;
  return p === "evidence" || p === "inferred" ? ` <span class="mwp-tag" data-provenance="${p}">${p === "evidence" ? "Evidence" : "Inferred"}</span>` : "";
};

/** The panel for one node. kit: { typeHue, looks } from the navigator. */
export function detailHtml(nav, e, kit) {
  if (nav.mwpNode !== e.id) { nav.mwpNode = e.id; nav.mwpOpen = new Set(); }
  nav.mwpLines ??= new Map(); nav.mwpWait ??= new Set();
  const isTp = e.type === TP, kind = kindOf(e.type), hue = isTp ? 200 : kit.typeHue(e.type);
  const around = [...(nav.adj?.get(e.id) ?? [])].map((id) => nav.nodes.get(id)).filter((n) => n && !isNote(n));
  const tps = around.filter((n) => n.type === TP).sort((a, b) => a.timeIndex - b.timeIndex);
  const connections = around.filter((n) => n.type !== TP).length;
  const idn = nav.opts?.identityOf?.(e.id) ?? null;
  const propAka = e.props?.["Also known as"];
  const akaAll = idn?.names?.length > 1 ? idn.names.slice(1).map((n) => n.label) : Array.isArray(propAka) ? propAka : propAka ? [String(propAka)] : [];
  // Other names worth reading: never a fragment of the main name, never the same name twice, at most three.
  const words = (x) => " " + String(x ?? "").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim() + " ", main = words(e.label), seenAka = new Set();
  const akaClean = akaAll.map((a) => String(a).trim()).filter((a) => { const k = words(a); if (!k.trim() || main.includes(k) || seenAka.has(k)) return false; seenAka.add(k); return true; });
  const aka = akaClean.slice(0, 3).concat(akaClean.length > 3 ? [`+${akaClean.length - 3} more`] : []);

  // (1) picture: the identity reference leads; a monogram (or the time point's number) when there is none.
  const media = rankMedia(e), hero = media[0]?.thumbnail_url || e.thumbnail_url || "";
  const picture = hero
    ? `<figure class="mwp-hero${isCast(e.type) ? " is-cast" : isPlace(e.type) ? " is-place" : ""}"><img data-preview src="${esc(hero)}" alt="${esc(nameOf(e) || kind)}"></figure>`
    : `<div class="mwp-hero is-empty${isCast(e.type) ? " is-cast" : ""}" aria-hidden="true"><span class="mwp-mono">${isTp ? tpNo(e) : esc(initials(e.label))}</span></div>`;
  // (2) identity
  const stat = (n, one, many) => `<div class="mwp-stat"><b>${n}</b><span>${n === 1 ? one : many}</span></div>`;
  const identity = `<header class="mwp-id">
      <p class="mwp-kind">${isTp ? "Time point " + tpNo(e) : esc(kind)}${provenanceTag(e)}</p>
      ${nameOf(e) ? `<h3 class="mwp-title${nameOf(e).length > 64 ? " is-long" : ""}">${esc(nameOf(e))}</h3>` : ""}
      ${aka.length ? `<p class="mwp-aka">Also known as ${esc(aka.join(" · "))}</p>` : ""}
      <div class="mwp-stats">${stat(connections, "connection", "connections")}${isTp ? "" : stat(tps.length, "time point", "time points")}</div>
    </header>`;
  // (3) media by priority (the picture above is not repeated)
  const rest = media.filter((m) => m.thumbnail_url !== hero), mOpen = nav.mwpOpen.has("media"), mList = mOpen ? rest : rest.slice(0, MEDIA);
  const mediaHtml = rest.length ? section("Media", rest.length, `<div class="mwp-media" data-media-gallery>${mList.map((m) => `<figure>
      <img src="${esc(m.thumbnail_url)}" alt="${esc(m.label || m.role || "")}" loading="lazy" data-media-id="${esc(m.media_id)}">
      <figcaption>${m.reference ? '<span class="mwp-tag">Reference</span>' : ""}<span>${esc(m.label || m.role || "")}</span></figcaption>
      ${m.time_point && nav.nodes.get(m.time_point) ? `<button type="button" class="mwp-link" data-node="${esc(m.time_point)}">Time point ${tpNo(nav.nodes.get(m.time_point))}</button>` : ""}
    </figure>`).join("")}</div>${more("media", mOpen, rest.length, MEDIA)}`, "Media") : "";
  // (4) time points: their picture, else their label; each opens that time point (the ones in view come first)
  const tOpen = nav.mwpOpen.has("tps"), tFrom = Math.max(0, Math.min(tps.length - TILES, tps.findIndex((t) => nav.inWindow(t.timeIndex))));
  const tList = tOpen ? tps : tps.slice(tFrom, tFrom + TILES);
  const tpHtml = !isTp && tps.length ? section("Time points", tps.length, `<div class="mwp-tiles">${tList.map((t) => {
      const img = thumbOf(t);
      return `<button type="button" class="mwp-tile${nav.inWindow(t.timeIndex) ? " is-inview" : ""}" data-node="${esc(t.id)}" aria-label="Time point ${tpNo(t)}">
        ${img ? `<img src="${esc(img)}" alt="" loading="lazy">` : `<span class="mwp-tile-n">${tpNo(t)}</span>`}<span class="mwp-tile-l${nameOf(t) ? "" : " is-quiet"}">${img ? `<b>${tpNo(t)}</b> ` : ""}${esc(cap(nameOf(t)) || "Time point " + tpNo(t))}</span><span class="mwp-go" aria-hidden="true">›</span></button>`;
    }).join("")}</div>${more("tps", tOpen, tps.length, tList.length)}`, "Time points", tps.some((t) => nav.inWindow(t.timeIndex)) ? LEGEND : "") : "";
  // (5) dialogue per time point, starting at the first one in view
  let dlgHtml = "";
  const spoken = spokenTps(nav, e, tps);
  if (spoken.length) {
    const dOpen = nav.mwpOpen.has("dlg"), from = Math.max(0, spoken.findIndex((t) => nav.inWindow(t.timeIndex)));
    const list = dOpen ? spoken : spoken.slice(from, from + SCRIPTS);
    dlgHtml = section("Dialogue", isTp ? null : spoken.length, list.map((t) => scriptBlock(nav, t, isCast(e.type) ? e.id : null)).join("") + more("dlg", dOpen, spoken.length, list.length));
  }
  const actionHtml = isTp && e.props?.action && e.props.action !== nameOf(e) ? `<p class="mwp-action">${esc(e.props.action)}</p>` : "";
  // Where each name appears, with the script behind it.
  const nameList = idn?.names?.length ? idn.names : !isTp && tps.length ? [{ id: e.id, label: e.label, timepoints: tps.map((t) => t.id) }] : [];
  const shown = nameList.filter((n) => n.timepoints?.length);
  const namesHtml = shown.length ? section(shown.length > 1 ? "Script by name" : "Script", null, shown.map((n) => nameRow(nav, n.id, n.label, n.timepoints, shown.length > 1)).join(""), shown.length > 1 ? "Where each name appears" : "Script") : "";
  const areas = (idn?.areas ?? []).filter((a) => a.timepoints?.length || a.members?.length || a.present?.length);
  const areasHtml = areas.length ? section("Areas", areas.length, areas.map((a) => `<div class="mwp-area">
      ${nameRow(nav, a.id, a.label, a.timepoints ?? [], true)}
      ${(a.members ?? []).filter((m) => m.timepoints?.length).map((m) => nameRow(nav, m.id, m.label, m.timepoints, true)).join("")}
      ${(a.present ?? []).map((p) => `<div class="mwp-name"><div class="mwp-name-head">${nodeButton(nav, p.node)}</div>${chips(nav, p.timepoints ?? [], "here:" + a.id + p.node)}</div>`).join("")}
    </div>`).join("")) : "";
  const dis = idn?.disguises ?? [];
  const disHtml = dis.length ? section("Disguises", null, dis.map((d, i) => `<div class="mwp-name"><div class="mwp-name-head">${d.node === e.id ? `Disguise of ${nodeButton(nav, d.of)}` : `In disguise as ${nodeButton(nav, d.node)}`}</div>${chips(nav, d.timepoints ?? [], "dis:" + i)}</div>`).join("")) : "";
  const looks = kit.looks(e.props?.identities, e.media, (id) => (nav.nodes.get(id)?.timeIndex == null ? null : nav.nodes.get(id).timeIndex + 1));
  // Links in view, by kind: each opens that node (dialogue already has its own section).
  const links = [...nav.scopedNeighbours(e)].map((id) => nav.nodes.get(id)).filter((n) => n && n.type !== TP && !isNote(n) && !isDialogue(n.type));
  const byKind = new Map();
  for (const n of links.sort((a, b) => (b.sdeg ?? 0) - (a.sdeg ?? 0) || String(a.label).localeCompare(String(b.label)))) {
    const k = kindOf(n.type);
    byKind.has(k) ? byKind.get(k).push(n) : byKind.set(k, [n]);
  }
  const linksHtml = byKind.size ? section(isTp ? "In this time point" : "Connections in view", null, [...byKind].map(([k, list]) => {
    const key = "lk:" + k, open = nav.mwpOpen.has(key), shownL = open ? list : list.slice(0, LINKS);
    return `<div class="mwp-group"><p class="mwp-group-h" style="--mwp-dot:${kit.typeHue(list[0].type)}">${esc(plural(k, list.length))}<span class="mwp-n">${list.length}</span></p>
      <div class="mwp-links">${shownL.map((n) => `<button type="button" class="mwp-pill" data-node="${esc(n.id)}" title="${esc(nameOf(n))}">${esc(nameOf(n))}</button>`).join("")}${more(key, open, list.length, LINKS)}</div></div>`;
  }).join(""), "Links") : "";

  return `<div class="mwp" style="--mwp-hue:${hue}">
    <button type="button" class="mwp-close" data-mwp-act="close" aria-label="Close details" title="Close (Esc)"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
    ${picture}${identity}${actionHtml}${mediaHtml}${tpHtml}${dlgHtml}${namesHtml}${areasHtml}${disHtml}${looks}${details(e)}${linksHtml}
  </div>`;
}

/** Panel controls: close, and show all / show less (reset when another node opens). */
export function panelAct(nav, act, key) {
  if (act === "close") return nav.select(null);
  if (act === "toggle") {
    nav.mwpOpen.has(key) ? nav.mwpOpen.delete(key) : nav.mwpOpen.add(key);
    nav.renderDetail();
  }
}
