import { Application as e, Container as t, Graphics as n, Sprite as r, Text as i, Texture as a } from "pixi.js";
import { forceCollide as o, forceLink as s, forceManyBody as c, forceSimulation as l, forceY as u } from "d3-force";
import { animate as d } from "motion";
//#region src/types.ts
var f = [
	"L6",
	"L5",
	"L4",
	"L3",
	"L2",
	"L1"
], p = {
	L1: "Root atoms",
	L2: "Story foundations",
	L3: "World & events",
	L4: "Entities",
	L5: "Structure",
	L6: "Expression",
	U: "Unassigned"
}, m = {
	L1: 268,
	L2: 228,
	L3: 168,
	L4: 38,
	L5: 330,
	L6: 196,
	U: 220
}, h = (e) => {
	let t = e.match(/^L([1-6])(?![0-9])/);
	return t ? "L" + t[1] : "U";
}, g = (e) => e.replace(/^L[1-6]\./, "").replace(/_/g, " ").toLowerCase(), _ = {
	CAST: 135,
	LOCATION: 275,
	PROP: 320,
	TIME_OF_DAY: 48,
	DIALOGUE: 210,
	BEAT: 175
}, v = (e) => {
	let t = e.replace(/^L[1-6]\./, "");
	if (_[t] !== void 0) return _[t];
	let n = 0;
	for (let e of t) n = (n * 31 + e.charCodeAt(0)) % 997;
	return 30 + n * 137.5 % 300;
}, y = (e) => String(e ?? "").replace(/[&<>"]/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;"
})[e]);
//#endregion
//#region src/looks.ts
function b(e, t = [], n = () => null) {
	if (!Array.isArray(e) || !e.length) return "";
	let r = (e, n) => {
		let r = e && t.find((t) => t.media_id === e && t.thumbnail_url);
		return r ? `<figure class="min-w-0 rounded-lg border border-ink-700 bg-ink-900/60 p-1"><img src="${y(r.thumbnail_url)}" alt="${y(n)}" loading="lazy" class="h-20 w-full rounded-md object-contain"><figcaption class="mt-1 truncate px-1 text-[10px] text-ink-300">${y(n)}</figcaption></figure>` : "";
	}, i = e.map((e) => {
		let t = Array.isArray(e.states) ? e.states : [], i = e.age == null || e.age === "" ? "" : ` <span class="text-ink-400">· age ${y(e.age)}</span>`, a = e.is_base ? " <span class=\"rounded bg-ink-800 px-1 text-[9px] uppercase tracking-wider text-ink-300\">base</span>" : "", o = t.length ? t.map((e) => {
			let t = (Array.isArray(e.time_points) ? e.time_points : []).map(n).filter((e) => e != null).sort((e, t) => e - t);
			return `<div class="flex gap-2 pl-2 text-[11px]"><span class="min-w-0 flex-1 break-words">${y(e.differences || "Look")}</span><span class="shrink-0 tabular-nums text-ink-400">${t.length ? "time point " + t.join(", ") : "no time point"}</span><span class="shrink-0 ${e.confirmed ? "text-focus" : "text-ink-500"}">${e.confirmed ? "confirmed" : "suggested"}</span></div>`;
		}).join("") : "<div class=\"pl-2 text-[11px] text-ink-500\">No looks yet</div>", s = r(e.sheet_media_id, "Sheet") + r(e.icon_media_id, "Icon");
		return `<div class="rounded-lg bg-ink-900 p-2"><div class="font-medium">${y(e.name || "Unnamed")}${a}${i}</div>${s ? `<div class="mt-2 grid grid-cols-2 gap-2">${s}</div>` : ""}<div class="mt-2 space-y-1">${o}</div></div>`;
	}).join("");
	return `<section class="mt-4 mb-4" aria-label="Looks"><div class="mb-2 text-[10px] font-bold uppercase tracking-[.18em] text-ink-300">Looks · ${e.length}</div><div class="space-y-2">${i}</div></section>`;
}
function x(e, t) {
	return e === "identities" || /(^|_)(media|ids?)($|_)/i.test(e) || JSON.stringify(t ?? null).includes("media_id");
}
//#endregion
//#region src/navigator.ts
var S = "TIME_POINT", C = (e) => /(^|\.)BEAT$/.test(e), w = (e) => /(^|\.)dialogue$/i.test(e), T = (e) => /(^|\.)(cast|character)$/i.test(e), E = (e) => T(e) || /(^|\.)props?$/i.test(e), D = 28, O = (e, t = D, n = 5.6, r = 13, i = 3) => {
	let a = e.length > t * i ? e.slice(0, t * i - 1) + "…" : e, o = Math.min(i, Math.max(1, Math.ceil(a.length / t)));
	return {
		L: a,
		w: Math.min(a.length, t) * n + 16,
		h: o * r + 10
	};
}, k = (e, t, n) => {
	t /= 100, n /= 100;
	let r = (t) => (t + e / 30) % 12, i = t * Math.min(n, 1 - n), a = (e) => n - i * Math.max(-1, Math.min(r(e) - 3, Math.min(9 - r(e), 1)));
	return Math.round(a(0) * 255) << 16 | Math.round(a(8) * 255) << 8 | Math.round(a(4) * 255);
}, A = (e) => e.type === S ? 0 : v(e.type), j = (e, t) => e.type === S ? t ? 85 : 35 : t ? 82 : 20, M = class _ {
	root;
	opts;
	static nextSidebarId = 1;
	app = new e();
	world = new t();
	edgeG = new n();
	nodeG = new n();
	frameLayer = new t();
	frameImages = /* @__PURE__ */ new Map();
	leaderG = new n();
	labels = new t();
	topG = new n();
	topText = new i({
		text: "",
		style: {
			fontFamily: "Segoe UI",
			fontSize: 10,
			fill: 1448226,
			wordWrap: !0,
			breakWords: !0,
			wordWrapWidth: 160,
			lineHeight: 13
		},
		resolution: 3
	});
	labelPool = [];
	labOff = /* @__PURE__ */ new Map();
	sim;
	nodes = /* @__PURE__ */ new Map();
	links = [];
	adj = /* @__PURE__ */ new Map();
	tps = [];
	W = 800;
	H = 600;
	center = 0;
	span = 6;
	anchored = !0;
	hiddenLevels = /* @__PURE__ */ new Set();
	hiddenTypes = /* @__PURE__ */ new Set();
	hiddenNodes = /* @__PURE__ */ new Set();
	solo = /* @__PURE__ */ new Set();
	selected = null;
	hover = null;
	el;
	panelOpen = !1;
	ready;
	keepLayout = !1;
	stableIds = /* @__PURE__ */ new Set();
	windowStart = null;
	settleAt = 0;
	lastFrameAt = 0;
	nodeDragActive = !1;
	timelineDragActive = !1;
	constructor(e, t = {}) {
		this.root = e, this.opts = t, e.classList.add("sa-graph-navigator");
		let n = `gn-sidebar-${_.nextSidebarId++}`;
		e.innerHTML = `
    <div data-layout class="gn-layout h-full bg-ink-900 text-[12px] text-ink-100">
      <div class="relative grid min-h-0 grid-cols-[52px_1fr] grid-rows-[1fr_60px]">
        <div class="flex flex-col items-center gap-2 border-r border-ink-700 bg-ink-950/60 py-3">
          <span class="text-[9px] font-semibold tracking-[.2em] text-ink-500 [writing-mode:vertical-rl] rotate-180">IN VIEW</span>
          <input data-span type="range" min="1" max="20" value="6" class="gn-vrange flex-1">
          <span data-spanval class="text-sm font-bold tabular-nums text-focus">6</span>
        </div>
        <div data-stage class="relative min-h-0 overflow-hidden bg-[radial-gradient(ellipse_at_50%_35%,#141c38_0%,#0b1020_65%)]">
          <div data-hud class="pointer-events-none absolute left-4 top-3 z-10 text-[11px] text-ink-300"></div>
        </div>
        <div class="border-t border-r border-ink-700 bg-ink-950/60"></div>
        <div data-bar class="relative cursor-pointer select-none border-t border-ink-700 bg-ink-950/60">
          <div data-track class="absolute inset-x-8 top-1/2 h-[3px] -translate-y-1/2 rounded-full bg-ink-700"></div>
          <div data-win title="Drag to move the window; drag an edge to resize it" style="height:14px;background:rgba(92,200,255,.14);border:1px solid rgba(92,200,255,.55);touch-action:none" class="absolute top-1/2 -translate-y-1/2 cursor-grab rounded-full active:cursor-grabbing">
            <div style="position:absolute;left:6px;right:6px;top:50%;height:3px;transform:translateY(-50%);border-radius:9999px;background:rgba(92,200,255,.8);pointer-events:none"></div>
            <div data-win-edge="l" style="position:absolute;left:-4px;top:-5px;bottom:-5px;width:10px;cursor:ew-resize"></div>
            <div data-win-edge="r" style="position:absolute;right:-4px;top:-5px;bottom:-5px;width:10px;cursor:ew-resize"></div>
          </div>
        </div>
      </div>
      <div class="gn-sidebar-rail flex justify-center border-l border-ink-700 bg-ink-950/60 pt-3">
        <button data-panel-toggle type="button" aria-controls="${n}" aria-expanded="false" aria-label="Show graph sidebar" title="Show graph sidebar" class="grid size-6 place-items-center rounded-md border border-ink-700 bg-ink-800 text-ink-300 transition-colors hover:border-ink-500 hover:text-ink-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-focus">
          <svg data-chevron viewBox="0 0 24 24" class="size-4 transition-transform duration-200" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m15 6-6 6 6 6"/></svg>
        </button>
      </div>
      <aside id="${n}" data-sidebar aria-label="Graph sidebar" class="gn-sidebar grid min-h-0 grid-rows-[auto_1fr] border-l border-ink-700 bg-ink-850">
        <section data-vis class="max-h-[55vh] overflow-auto border-b border-ink-700 p-3"></section>
        <section data-detail class="min-h-0 overflow-auto p-4" hidden></section>
      </aside>
    </div>`;
		let r = (t) => e.querySelector(`[data-${t}]`);
		this.el = {
			stage: r("stage"),
			vis: r("vis"),
			detail: r("detail"),
			sidebar: r("sidebar"),
			toggle: r("panel-toggle"),
			bar: r("bar"),
			track: r("track"),
			win: r("win"),
			span: r("span"),
			spanVal: r("spanval"),
			hud: r("hud")
		}, this.setPanelOpen(!1), this.ready = this.init();
	}
	async init() {
		await this.app.init({
			resizeTo: this.el.stage,
			antialias: !0,
			backgroundAlpha: 0,
			resolution: window.devicePixelRatio || 1,
			autoDensity: !0
		}), this.el.stage.appendChild(this.app.canvas), this.world.addChild(this.edgeG, this.frameLayer, this.nodeG, this.leaderG, this.labels, this.topG, this.topText), this.topText.anchor.set(.5, .5), this.app.stage.addChild(this.world), this.sim = l([]).alphaDecay(.035).velocityDecay(.6).alphaMin(.002).force("link", s([]).id((e) => e.id).distance((e) => e.tp ? 0 : 56).strength((e) => e.tp ? 0 : .35)).force("charge", c().strength(-46).distanceMax(240).theta(.9)).force("collide", o((e) => this.collideR(e)).iterations(2)).force("level", u((e) => this.levelY(e)).strength((e) => this.anchored ? w(e.type) ? .3 : /prop/i.test(e.type) ? .5 : .28 : 0)).force("time", (e) => this.timeForce(e)).force("gimbal", () => this.gimbal()), this.measure(), new ResizeObserver(() => {
			let e = [this.W, this.H];
			this.measure(), (e[0] !== this.W || e[1] !== this.H) && (this.userLayoutChange(), this.placeLinear(!0), this.renderBar(!1), this.reheat(.2));
		}).observe(this.el.stage), this.sim.on("end", () => {
			this.nodeDragActive || this.timelineDragActive || (this.freezeLayout(), this.opts.onViewChange?.());
		}), this.app.ticker.add(() => this.frame()), this.bindInput();
	}
	measure() {
		let e = this.el.stage.getBoundingClientRect();
		e.width && e.height && (this.W = e.width, this.H = e.height, (this.app.screen.width !== this.W || this.app.screen.height !== this.H) && this.app.renderer.resize(this.W, this.H));
	}
	get tpY() {
		return this.H - 34;
	}
	get beatY() {
		return this.H - 70;
	}
	async load(e, t) {
		await this.ready, this.clearDetailScrollRestore(), this.sim.stop(), this.keepLayout = !1, this.stableIds.clear(), this.settleAt = 0, this.lastFrameAt = 0;
		for (let e of this.frameImages.keys()) this.releaseFrame(e);
		this.nodes.clear(), this.links = [], this.adj.clear(), this.tps = [], this.labOff.clear(), this.selected = this.hover = null, this.world.position.set(0, 0), this.world.scale.set(1);
		let n = t?.version === 1 ? t : void 0, r = (e) => Array.isArray(e) ? e.filter((e) => typeof e == "string") : [], i = (e, t) => typeof e == "number" && Number.isFinite(e) ? e : t;
		this.span = Math.max(1, Math.round(i(n?.span, 6))), this.windowStart = null, this.hiddenLevels = new Set(r(n?.hiddenLevels)), this.hiddenTypes = new Set(r(n?.hiddenTypes)), this.hiddenNodes = new Set(r(n?.hiddenNodes)), this.solo = new Set(r(n?.solo)), this.open = new Set(r(n?.expanded)), this.anchored = n?.anchored !== !1, this.setPanelOpen(n?.panelOpen === !0, !1), this.measure(), e.timepoints.forEach((e) => this.addTimepoint(e, !0)), e.nodes.forEach((e) => this.addNode(e, !0)), e.edges.forEach((e) => this.addEdge(e, !0));
		let a = typeof n?.centerId == "string" ? this.nodes.get(n.centerId) : void 0;
		if (this.center = Math.max(0, Math.min(Math.round(a?.timeIndex ?? i(n?.center, Math.floor((this.span - 1) / 2))), Math.max(0, this.tps.length - 1))), n) {
			let e = typeof n.anchor?.timepoint == "string" ? this.nodes.get(n.anchor.timepoint) : void 0;
			this.windowStart = Math.max(0, Math.round(e?.timeIndex == null ? i(n.windowStart, 0) : e.timeIndex - i(n.anchor?.offset, 0)));
			let [t, r] = this.windowRange();
			(this.center < t || this.center > r) && (this.center = t + Math.max(0, Math.min(r - t, Math.round(i(n.center, t) - i(n.windowStart, t)))));
		}
		cancelAnimationFrame(this.gRaf), this.gRaf = 0, this.gTarget = null, this.gPos = this.center, this.selected = typeof n?.selected == "string" ? this.nodes.get(n.selected) ?? null : null, this.world.position.set(i(n?.camera?.x, 0), i(n?.camera?.y, 0)), this.world.scale.set(Math.max(.1, Math.min(10, i(n?.camera?.scale, 1)))), this.el.span.value = String(this.span), this.el.spanVal.textContent = String(this.span), this.commit(0, !0), this.placeLinear(!0);
		let o = [], s = this.W / Math.max(1, i(n?.viewport?.width, this.W)), c = this.H / Math.max(1, i(n?.viewport?.height, this.H));
		for (let e of Array.isArray(n?.layout) ? n.layout : []) {
			let t = this.nodes.get(e?.id);
			t && !t.linear && Number.isFinite(e.x) && Number.isFinite(e.y) && (o.push({
				n: t,
				fx: t.fx,
				fy: t.fy
			}), t.x = t.fx = e.x * s, t.y = t.fy = e.y * c, Number.isFinite(e.ox) && Number.isFinite(e.oy) && this.labOff.set(t.id, {
				ox: e.ox,
				oy: e.oy
			}));
		}
		this.snapAppearance(), this.frame(), this.refreshCollide(), this.sim.alpha(n ? .3 : 1);
		for (let e = 0; e < (n ? 40 : 220); e++) this.sim.tick();
		for (let { n: e, fx: t, fy: n } of o) e.fx = t, e.fy = n, e.vx = e.vy = 0;
		this.placeLinear(!0), this.snapAppearance(), this.frame(), this.freezeLayout(), this.restoreDetailScroll(Math.max(0, i(n?.detailScroll, 0))), this.el.vis.scrollTop = Math.max(0, i(n?.tracksScroll, 0));
		for (let e of this.el.vis.querySelectorAll("[data-scroll-key]")) e.scrollTop = Math.max(0, i(n?.trackListScroll?.[e.dataset.scrollKey], 0));
	}
	async sync(e) {
		await this.ready;
		let [t] = this.windowRange(), n = this.tps[this.center]?.id, r = this.center - t, i = this.selected?.type === S && this.inWindow(this.selected.timeIndex) ? this.selected.id : n ?? this.tps[t]?.id, a = (i ? this.nodes.get(i)?.timeIndex ?? t : t) - t, o = new Set(this.sim.nodes().map((e) => e.id)), s = new Map(this.sim.nodes().filter((e) => !e.linear).map((e) => [e.id, {
			x: e.x,
			y: e.y,
			fx: e.fx,
			fy: e.fy
		}])), c = this.tps.map((e) => e?.id), l = this.selected?.id, u = new Set([...e.nodes, ...e.timepoints].map((e) => e.id)), d = !1;
		for (let e of this.nodes.keys()) u.has(e) || (this.releaseFrame(e), this.nodes.delete(e), this.adj.delete(e), this.labOff.delete(e), d = !0, this.selected?.id === e && (this.selected = null), this.hover?.id === e && (this.hover = null));
		let f = new Set(e.edges.map((e) => JSON.stringify([
			e.source,
			e.target,
			e.kind || ""
		]))), p = this.links.filter((e) => u.has(e.source.id) && u.has(e.target.id) && f.has(JSON.stringify([
			e.source.id,
			e.target.id,
			e.kind || ""
		])));
		if (p.length !== this.links.length || d) {
			this.links = p;
			for (let e of this.nodes.values()) e.deg = 0, this.adj.set(e.id, /* @__PURE__ */ new Set());
			for (let e of p) this.adj.get(e.source.id).add(e.target.id), this.adj.get(e.target.id).add(e.source.id), e.source.deg++, e.target.deg++;
			d = !0;
		}
		this.tps = [];
		for (let t of e.timepoints) {
			let e = this.nodes.get(t.id);
			e ? (Object.assign(e, {
				label: t.label,
				timeIndex: t.index,
				thumbnail_url: t.thumbnail_url,
				thumbnail_ratio: t.thumbnail_ratio,
				media: t.media,
				props: t.props ?? {
					start: t.start,
					end: t.end
				}
			}), this.tps[t.index] = e) : this.addTimepoint(t, !0);
		}
		let m = [], g = !1;
		for (let t of e.nodes) {
			let e = this.nodes.get(t.id);
			e ? (g ||= e.type !== t.type, e.linear && !C(t.type) && (e.fx = e.fy = void 0), Object.assign(e, t, {
				level: h(t.type),
				linear: C(t.type),
				props: t.props,
				thumbnail_url: t.thumbnail_url
			})) : (this.addNode(t, !0), m.push(this.nodes.get(t.id)));
		}
		let _ = this.links.length;
		for (let t of e.edges) this.addEdge(t, !0);
		let v = this.tps.length !== c.length || this.tps.some((e, t) => e?.id !== c[t]);
		if (!d && !m.length && this.links.length === _ && !v && !g) {
			this.renderVis(), this.renderDetail();
			return;
		}
		this.windowStart = Math.max(0, i ? (this.nodes.get(i)?.timeIndex ?? t + a) - a : t), this.center = Math.max(0, Math.min(n ? this.nodes.get(n)?.timeIndex ?? this.center : this.center, Math.max(0, this.tps.length - 1)));
		let [y, b] = this.windowRange();
		(this.center < y || this.center > b) && (this.center = y + Math.max(0, Math.min(b - y, r))), this.sim.stop(), this.keepLayout = !1, this.settleAt = 0, this.commit(0, !0), this.placeLinear(!0), this.snapAppearance(), this.refreshCollide();
		let x = [];
		for (let [e, t] of s) {
			let n = this.nodes.get(e);
			n && !n.linear && (x.push({
				n,
				fx: t.fx,
				fy: t.fy
			}), n.x = n.fx = t.x, n.y = n.fy = t.y, n.vx = n.vy = 0);
		}
		this.sim.alpha(.3);
		for (let e = 0; e < 40; e++) this.sim.tick();
		for (let { n: e, fx: t, fy: n } of x) e.fx = t, e.fy = n, e.vx = e.vy = 0;
		this.snapAppearance(), this.freezeLayout(o), l && !this.selected && this.opts.onSelect?.(null);
	}
	addTimepoint(e, t = !1) {
		let n = {
			id: e.id,
			type: S,
			label: e.label,
			level: "T",
			timeIndex: e.index,
			thumbnail_url: e.thumbnail_url,
			thumbnail_ratio: e.thumbnail_ratio,
			media: e.media,
			act: 0,
			deg: 0,
			r: 0,
			a: 0,
			linear: !0,
			props: e.props ?? {
				start: e.start,
				end: e.end
			}
		};
		n.fx = n.tx = this.tpTargetX(e.index), n.fy = this.tpY, this.nodes.set(e.id, n), this.tps[e.index] = n, this.adj.set(e.id, /* @__PURE__ */ new Set()), t || this.commit(.35);
	}
	addNode(e, t = !1) {
		if (this.nodes.has(e.id)) return;
		let n = {
			...e,
			level: h(e.type),
			act: 0,
			deg: 0,
			r: 0,
			a: 0,
			x: this.W / 2,
			y: this.H / 2,
			linear: C(e.type)
		};
		this.nodes.set(e.id, n), this.adj.set(e.id, /* @__PURE__ */ new Set()), t || this.commit(.35);
	}
	addEdge(e, t = !1) {
		let n = this.nodes.get(e.source), r = this.nodes.get(e.target);
		if (!n || !r || this.adj.get(n.id).has(r.id)) return;
		this.links.push({
			source: n,
			target: r,
			kind: e.kind ?? e.relation,
			tp: n.type === S || r.type === S
		}), this.adj.get(n.id).add(r.id), this.adj.get(r.id).add(n.id), n.deg++, r.deg++;
		let i = n.type === S ? n : r.type === S ? r : null, a = i === n ? r : n;
		i && !a.linear && a.deg === 1 && (a.x = (i.tx ?? 0) + (Math.random() - .5) * 40, a.y = this.levelY(a) + (Math.random() - .5) * 20), t || this.commit(.25);
	}
	commit(e, t = !1) {
		this.computeActivity();
		let n = [...this.nodes.values()].filter((e) => this.visible(e) && this.inScope(e)), r = new Set(n);
		for (let e of n) if (!e.linear && e.r < .5) {
			let t = 0, n = 0;
			for (let r of this.adj.get(e.id)) {
				let e = this.nodes.get(r);
				e.type === S && this.inWindow(e.timeIndex) && (t += e.tx, n++);
			}
			n && (e.x = t / n + (Math.random() - .5) * 30, e.y = this.levelY(e) + (Math.random() - .5) * 20, e.vx = e.vy = 0);
		}
		for (let e of this.nodes.values()) r.has(e) || (e.r = 0, e.a = 0, this.labOff.delete(e.id));
		this.sim.nodes(n);
		let i = n.filter((e) => !e.linear).length || 1, a = this.W * (this.tpY - 60);
		this.sim.force("charge").strength(-Math.max(30, Math.min(600, a / i / 9)) * (this.anchored ? 1 : .4)).distanceMax(Math.max(this.W, this.H)), this.sim.force("link").distance((e) => e.tp ? 0 : Math.max(40, Math.min(160, Math.sqrt(a / i) * .9))), this.sim.force("link").links(this.links.filter((e) => r.has(e.source) && r.has(e.target))), this.el.span.max = String(Math.max(1, this.tps.length)), this.computeActivity(), this.placeLinear(), this.renderBar(!t), this.renderVis(), this.renderDetail(), this.reheat(e);
	}
	scrollV = 0;
	_tk = 0;
	gimbal() {
		this._tk++;
		let e = 0, t = 0;
		for (let n of this.tps) if (n) {
			let r = n._px ?? n.fx;
			e += Math.abs(n.fx - r), n._px = n.fx, t++;
		}
		this.scrollV = this.scrollV * .8 + (t ? e / t : 0) * .2, Math.min(5, 1 + this.scrollV * .6);
		let n = 12 + this.scrollV * 4;
		for (let e of this.sim.nodes()) {
			if (e.linear || e.type === S || e.fx != null) continue;
			if (this.anchored && e.tx != null) {
				let t = Math.max(30, Math.min(this.W - 30, e.tx));
				e.x += (t - e.x) * (.05 + Math.min(.2, this.scrollV * .05));
			}
			e.vx *= .9, e.vy *= .85, Math.abs(e.vx) < .05 && (e.vx = 0), Math.abs(e.vy) < .08 && (e.vy = 0);
			let t = w(e.type) ? 1.5 : 1;
			e.vy = Math.max(-1.6 * t, Math.min(1.6 * t, e.vy)), e.vx = Math.max(-n * t, Math.min(n * t, e.vx));
		}
		let r = this.sim.nodes().filter((e) => w(e.type) && e.a > .15);
		for (let e = 0; e < 4; e++) for (let e = 0; e < r.length; e++) for (let t = e + 1; t < r.length; t++) {
			let n = r[e], i = r[t], a = this.bb(n), o = this.bb(i), s = i.x - n.x, c = i.y - n.y, l = (a.w + o.w) / 2 + 2 - Math.abs(s), u = (a.h + o.h) / 2 + 2 - Math.abs(c);
			if (!(l <= 0 || u <= 0)) {
				if (u < l) {
					let e = (c >= 0 ? 1 : -1) * u / 2;
					n.y -= e, i.y += e, n.vy * e > 0 && (n.vy = 0), i.vy * e < 0 && (i.vy = 0);
				} else {
					let e = (s >= 0 ? 1 : -1) * l / 2;
					n.x -= e, i.x += e, n.vx * e > 0 && (n.vx = 0), i.vx * e < 0 && (i.vx = 0);
				}
			}
		}
		let i = this.sim.nodes().filter((e) => !e.linear && e.a > .15 && /action|prop/i.test(e.type));
		for (let e of i) for (let t = 0; t < 6; t++) {
			let t = !1;
			for (let n of r) {
				let r = this.bb(n), i = r.w / 2 + e.r + 5, a = r.h / 2 + e.r + 5;
				Math.abs(e.x - n.x) < i && Math.abs(e.y - n.y) < a && (e.y = n.y + a, e.vy < 0 && (e.vy = 0), t = !0);
			}
			if (!t) break;
		}
		let a = this.sim.force("link")?.links?.() ?? [];
		for (let e of a) {
			if (!/inside/i.test(e.kind ?? "")) continue;
			let t = e.source, n = e.target;
			if (n.y == null) continue;
			let r = n.y + n.r + t.r + 14;
			t.y < r && (t.y = r, t.vy < 0 && (t.vy = 0));
		}
		let o = this.sim.force("link")?.links?.() ?? [];
		for (let e of o) {
			if (!/done_by/i.test(e.kind ?? "")) continue;
			let t = e.source, n = e.target;
			if (!/action/i.test(t.type) || n.y == null) continue;
			let r = n.y + n.r + t.r + 6;
			t.y < r && (t.y = r, t.vy < 0 && (t.vy = 0));
		}
	}
	_dk = "";
	_dtp = /* @__PURE__ */ new Set();
	tpOf(e) {
		let t = -1;
		for (let n of this.adj.get(e.id) ?? []) {
			let e = this.nodes.get(n);
			e?.type === S && (t < 0 || e.timeIndex < t) && (t = e.timeIndex);
		}
		return t;
	}
	bb(e) {
		let t = O(e.label);
		if (!this.anchored) return {
			...t,
			dot: !1,
			fs: 10,
			lh: 13
		};
		let n = O(e.label, 18, 5, 12, 4), r = e;
		if (r._tk !== this._tk && !(r._lock > this._tk)) {
			r._tk = this._tk;
			let i = r._rx ?? e.x, a = r._lane ?? 0, o = Math.min(i - 4, this.W - 4 - i) * 2 + 40;
			for (let t of this.sim.nodes()) {
				let n = t;
				if (t === e || !w(t.type) || (n._lane ?? 0) !== a) continue;
				let r = n._tier === 2 ? 5 : n._tier === 1 ? 50 : 80;
				o = Math.min(o, (Math.abs((n._rx ?? t.x) - i) - r) * 2);
			}
			let s = r._tier ?? 0, c = [
				t.w,
				n.w,
				0
			], l = o >= t.w ? 0 : o >= n.w ? 1 : 2;
			l > s && o > c[s] - 30 && (l = s), l < s && o < c[l] + 60 && (l = s), r._tier !== void 0 && l !== r._tier && (r._lock = this._tk + 90), r._tier = l;
		}
		return r._tier === 0 ? {
			...t,
			dot: !1,
			fs: 10,
			lh: 13
		} : r._tier === 1 ? {
			...n,
			dot: !1,
			fs: 9,
			lh: 12
		} : e === this.hover || e === this.selected ? {
			...t,
			dot: !1,
			fs: 10,
			lh: 13
		} : {
			L: t.L,
			w: 10,
			h: 10,
			dot: !0,
			fs: 9,
			lh: 12
		};
	}
	collideR(e) {
		return w(e.type) ? this.bb(e).h / 2 + 4 : e.linear ? 0 : Math.max(e.r + 3, (e.lw ?? 0) * .6, (e.lh ?? 0) + e.r);
	}
	refreshCollide() {
		this.sim.force("collide").radius((e) => this.collideR(e));
	}
	reheat(e) {
		!this.keepLayout && this.sim && this.sim.alpha() < e && this.sim.alpha(e).restart();
	}
	snapAppearance() {
		let e = this.selected ?? this.hover, t = e ? this.scopedNeighbours(e) : null;
		for (let n of this.sim.nodes()) n.r = n.type === S ? n.act ? 7 : 4 : n.act ? Math.min(30, 3 + 2.6 * Math.sqrt(n.sdeg ?? 0)) : 2.6, n.a = e && n !== e && !t.has(n.id) ? .12 : n.act ? .95 : .28;
	}
	freezeLayout(e = new Set(this.sim.nodes().map((e) => e.id))) {
		this.keepLayout = !0, this.stableIds = e, this.settleAt = 0, this.sim.alpha(0).stop();
		for (let e of this.sim.nodes()) e.vx = e.vy = 0;
	}
	userLayoutChange() {
		this.keepLayout = !1, this.stableIds.clear(), this.settleAt = performance.now() + 2500;
	}
	levelY(e) {
		if (e.type === S) return this.tpY;
		if (e.linear) return this.beatY;
		if (!this.anchored) return this.H / 2;
		let t = (this.tpY || this.H - 60) - 40, n = e.type.toLowerCase();
		return 50 + (/location/.test(n) ? .08 : /character|cast/.test(n) ? .34 : /prop/.test(n) ? .88 + ([...e.id].reduce((e, t) => e * 37 + t.charCodeAt(0) | 0, 3) >>> 0) % 1e3 / 1e3 * .06 : /dialogue/.test(n) ? .64 : /action/.test(n) ? .72 + ([...e.id].reduce((e, t) => e * 33 + t.charCodeAt(0) | 0, 5) >>> 0) % 1e3 / 1e3 * .12 : .6) * (t - 50) + (/character|cast/.test(n) ? 40 : 0);
	}
	tpTargetX(e) {
		let [t, n] = this.windowRange(), r = n - t + 1, i = this.W;
		return e < t ? -24 - (t - e) * 6 : e > n ? i + 24 + (e - n) * 6 : i * (e - t + .5) / r;
	}
	placeLinear(e = !1) {
		for (let t of this.tps) t && (t.tx = this.tpTargetX(t.timeIndex), t.fy = this.tpY, e && (t.fx = t.tx, t.x = t.tx, t.y = t.fy));
	}
	beatSpan(e) {
		let t = Infinity, n = -Infinity;
		for (let r of this.adj.get(e.id)) {
			let e = this.nodes.get(r);
			e.type === S && (t = Math.min(t, e.fx), n = Math.max(n, e.fx));
		}
		return t === Infinity ? [this.W / 2, this.W / 2] : [t, n];
	}
	timeForce(e) {
		let t = new Set(this.sim.nodes()), n = this._mouse;
		if (n) for (let e of t) {
			if (e.linear || e.type === S) continue;
			let t = n.x - e.x, r = n.y - e.y, i = Math.hypot(t, r);
			if (i > 120 || i < 2) continue;
			let a = 1 - i / 120, o = (Math.exp(1.8 * a) - 1) / (Math.E ** 1.8 - 1) * (e === this.hover ? 1 : .28);
			e.vx += t * o * .3, e.vy += r * o * .3;
		}
		let r = [];
		for (let e of t) {
			if (!w(e.type) || !this.anchored) continue;
			let n = null;
			for (let r of this.adj.get(e.id)) {
				let e = this.nodes.get(r);
				e.type === S && this.inWindow(e.timeIndex) ? n = e : T(e.type) && t.has(e);
			}
			n && r.push({
				n: e,
				tp: n
			});
		}
		r.sort((e, t) => e.tp.timeIndex - t.tp.timeIndex || (e.n.index ?? 0) - (t.n.index ?? 0));
		let i = /* @__PURE__ */ new Map();
		for (let e = 0; e < r.length; e++) i.set(r[e].n, e > 0 && r[e - 1].tp === r[e].tp ? i.get(r[e - 1].n) + 1 : 0);
		for (let { n: t, tp: n } of r) {
			let r = i.get(t), a = ([...t.id].reduce((e, t) => e * 31 + t.charCodeAt(0) | 0, 7) >>> 0) % 1e3 / 1e3 - .5, o = this.bb(t), s = n.fx + (r % 2 ? 1 : -1) * 16 + a * 24, c = this.levelY(t) + i.get(t) * (o.h + 8);
			t._lane = i.get(t), t._rx = s, t.vx += (s - t.x) * .375 * e * 3, t.vy += (c - t.y) * .45 * e * 3;
		}
		for (let e = 1; e < r.length; e++) {
			let t = r[e - 1].n, n = r[e].n;
			if (i.get(n) !== i.get(t) && r[e - 1].tp === r[e].tp) continue;
			let a = (this.bb(t).w + this.bb(n).w) / 2 + 6, o = n.x - t.x - a;
			o < 0 && Math.abs(n.y - t.y) < (this.bb(t).h + this.bb(n).h) / 2 + 6 && (t.vx += o * .25, n.vx -= o * .25);
		}
		if (!this.anchored) {
			let n = this.W / 2, r = this.H / 2;
			for (let i of t) {
				if (i.linear) continue;
				let t = .03 + .025 * Math.sqrt(i.sdeg ?? 0);
				i.vx += (n - i.x) * t * e, i.vy += (r - i.y) * t * e;
			}
		}
		for (let t of this.sim.nodes()) {
			if (!this.anchored) break;
			if (t.linear || w(t.type)) continue;
			let n = 0, r = 0;
			for (let e of this.adj.get(t.id)) {
				let t = this.nodes.get(e);
				if (t.type !== S) continue;
				let i = +!!this.inWindow(t.timeIndex);
				n += (t.fx ?? 0) * i, r += i;
			}
			let i = r ? n / r : this.W / 2, a = this.anchored ? r ? .3 : .08 : .02;
			if (/action/i.test(t.type) && this.anchored) {
				let e = null;
				for (let n of this.adj.get(t.id)) {
					let t = this.nodes.get(n);
					t.type === S && this.inWindow(t.timeIndex) && (!e || t.timeIndex < e.timeIndex) && (e = t);
				}
				e && (i = e.fx, a = .6);
				let n = 50 + .72 * (this.tpY - 40 - 50);
				t.y < n && (t.y = n, t.vy < 0 && (t.vy = 0));
			}
			t.tx = i, t.vx += (i - t.x) * a * Math.max(e, .05 * Math.min(5, 1 + this.scrollV * .6));
		}
		let a = this.selected;
		if (a && !a.linear) {
			let t = this.scopedNeighbours(a), n = this.W / 2, r = (this.tpY - 40) / 2 + 20;
			for (let i of this.sim.nodes()) {
				if (i.linear || i !== a && !t.has(i.id)) continue;
				let o = i === a ? .08 : .05;
				i.vx += (n - i.x) * o * e * 4, i.vy += (r - i.y) * o * e * 2;
			}
		}
		let o = this.anchored ? this.tpY - 56 : this.H - 24;
		for (let e of this.sim.nodes()) {
			if (e.linear) continue;
			let t = Math.max(e.r + 2, e.lw ?? 0), n = e.r + 2 + (e.lh ?? 0);
			e.x < 32 + t ? e.vx += (32 + t - e.x) * .3 : e.x > this.W - 32 - t && (e.vx -= (e.x - (this.W - 32 - t)) * .3), e.y < 44 + n ? e.vy += (44 + n - e.y) * .3 : e.y > o - e.r && (e.vy -= (e.y - (o - e.r)) * .3);
		}
	}
	windowRange() {
		let e = this.tps.length, t = Math.min(this.span, Math.max(e, 1)), n = Math.max(0, Math.min(Math.max(0, e - t), this.windowStart ?? this.center - Math.floor((t - 1) / 2)));
		return [n, Math.min(e - 1, n + t - 1)];
	}
	inWindow(e) {
		let [t, n] = this.windowRange();
		return e >= t && e <= n;
	}
	setWindow(e, t = this.span) {
		let n = Math.max(0, this.tps.length - 1), r = Math.max(0, Math.min(n, Math.round(e))), i = Math.max(1, Math.min(Math.max(1, this.tps.length), Math.round(t)));
		if (r === this.center && i === this.span && this.windowStart === null) return;
		this.windowStart = null, this.userLayoutChange(), this.center = r, this.span = i, this.el.span.value = String(i), this.el.spanVal.textContent = String(i), this.selected && !this.inScope(this.selected) && (this.selected = null), this.commit(.18);
		let [a, o] = this.windowRange();
		this.opts.onWindow?.(a, o), this.opts.onViewChange?.();
	}
	computeActivity() {
		for (let e of this.nodes.values()) {
			if (e.type === S) {
				e.act = +!!this.inWindow(e.timeIndex);
				continue;
			}
			let t = 0;
			for (let n of this.adj.get(e.id)) {
				let e = this.nodes.get(n);
				e.type === S && this.inWindow(e.timeIndex) && t++;
			}
			e.act = t;
		}
		for (let e of this.nodes.values()) {
			if (e.type === S) continue;
			let t = 0;
			for (let n of this.adj.get(e.id)) {
				let e = this.nodes.get(n);
				(e.type === S ? e.act : e.act > 0) && t++;
			}
			e.sdeg = t;
		}
	}
	inScope(e) {
		return e.type === S || e.act > 0;
	}
	scopedNeighbours(e) {
		let t = /* @__PURE__ */ new Set();
		for (let n of this.adj.get(e.id)) {
			let e = this.nodes.get(n);
			(e.type === S ? this.inWindow(e.timeIndex) : e.act > 0 && this.visible(e)) && t.add(n);
		}
		return t;
	}
	visible(e) {
		return e.type === S ? !0 : this.solo.size ? this.solo.has(e.type) || this.solo.has(e.level) || this.solo.has(e.id) : !this.hiddenLevels.has(e.level) && !this.hiddenTypes.has(e.type) && !this.hiddenNodes.has(e.id);
	}
	releaseFrame(e) {
		let t = this.frameImages.get(e);
		t && (this.frameImages.delete(e), t.image.onload = t.image.onerror = null, t.container.destroy({ children: !0 }), t.texture?.destroy(!0));
	}
	frameSize(e) {
		let t = this.W / Math.max(1, this.span), n = e.type === S ? Math.min(66, Math.max(22, t * .7)) : Math.max(34, e.r * 2);
		if (E(e.type)) {
			let t = Math.max(44, Math.min(76, e.r * 2.6));
			return {
				w: t,
				h: t
			};
		}
		let r = e.thumbnail_ratio, i = typeof r == "number" && Number.isFinite(r) && r > 0 ? Math.max(.44, Math.min(2.5, r)) : 16 / 9, a = e.type === S ? 54 : 82, o = Math.max(18, Math.min(n, a * i));
		return {
			w: o,
			h: o / i
		};
	}
	frameImage(e) {
		let i = e.thumbnail_url, o = this.frameImages.get(e.id);
		if (!i) return this.releaseFrame(e.id), null;
		try {
			let t = new URL(i, window.location.href);
			if (![
				"https:",
				"http:",
				"blob:"
			].includes(t.protocol)) return this.releaseFrame(e.id), null;
		} catch {
			return this.releaseFrame(e.id), null;
		}
		if (!o || o.url !== i) {
			let s = new Image();
			if (s.crossOrigin = "anonymous", s.referrerPolicy = "no-referrer", o) o.image.onload = o.image.onerror = null, o.image = s, o.url = i;
			else {
				let c = new t(), l = new r(a.EMPTY), u = new n();
				l.anchor.set(.5), l.mask = u, c.addChild(l, u), c.visible = !1, this.frameLayer.addChild(c), o = {
					url: i,
					image: s,
					container: c,
					sprite: l,
					mask: u
				}, this.frameImages.set(e.id, o);
			}
			let c = o;
			s.onload = () => {
				if (this.frameImages.get(e.id) !== c || c.image !== s || !s.naturalWidth || !s.naturalHeight) return;
				let t = c.texture;
				c.texture = a.from(s), c.sprite.texture = c.texture, t?.destroy(!0);
			}, s.onerror = () => {
				c.image === s && !c.texture && (c.container.visible = !1);
			}, s.src = i;
		}
		return o.texture ? o : null;
	}
	frame() {
		let e = performance.now(), t = this.lastFrameAt ? Math.min(100, Math.max(0, e - this.lastFrameAt)) : 1e3 / 60;
		this.lastFrameAt = e;
		let n = !this.keepLayout && this.settleAt > 0 && e >= this.settleAt && !this.nodeDragActive && !this.timelineDragActive;
		n && (this.sim.stop(), this.placeLinear(!0), this.snapAppearance());
		let r = 1 - .84 ** (t / (1e3 / 60));
		for (let e of this.tps) e && (e.fx += (e.tx - e.fx) * r, e.x = e.fx, e.y = e.fy, Math.abs(e.tx - e.fx) > .5 && this.reheat(.3));
		let i = this.sim.nodes();
		for (let e of i) if (e.linear && e.type !== S) {
			let [t, n] = this.beatSpan(e);
			e.bx0 = t, e.bx1 = n, e.fx = e.x = (t + n) / 2, e.fy = e.y = this.beatY;
		}
		if (n) {
			this.refreshCollide();
			for (let e = 0; e < 220 && this.sim.alpha() >= this.sim.alphaMin(); e++) this.sim.tick();
			this.sim.alpha() < this.sim.alphaMin() ? (this.freezeLayout(), this.opts.onViewChange?.()) : (this.settleAt = e + 250, this.sim.restart());
		}
		let a = this.selected ?? this.hover, o = a ? this.scopedNeighbours(a) : null;
		for (let e of i) {
			let t = e.act ? Math.min(30, 3 + 2.6 * Math.sqrt(e.sdeg ?? 0)) : 2.6, n = e.act ? 7 : 4, r = a && e !== a && !o.has(e.id) ? .12 : e.act ? .95 : .28;
			e.r += ((e.type === S ? n : t) - e.r) * .14, e.a += (r - e.a) * .14;
		}
		let s = this.edgeG.clear(), c = this.nodeG.clear(), l = new Set(i);
		this.topG.clear();
		for (let e of this.frameImages.values()) e.container.visible = !1;
		let u = [
			!1,
			!1,
			!1
		];
		for (let e of [
			0,
			1,
			2
		]) {
			for (let t of this.links) {
				let n = t.source, r = t.target;
				if (!l.has(n) || !l.has(r) || !this.anchored && t.tp || n.type === S && !n.act || r.type === S && !r.act) continue;
				let i = a && (n === a || r === a), o = n.act > 0 && r.act > 0;
				(i ? 2 : +!!o) === e && (s.moveTo(n.x, n.y).lineTo(r.x, r.y), u[e] = !0);
			}
			u[e] && s.stroke([
				{
					width: .6,
					color: 6583435,
					alpha: a ? .03 : .07
				},
				{
					width: .9,
					color: 10466520,
					alpha: a ? .08 : .2
				},
				{
					width: 1.4,
					color: 16777215,
					alpha: .7
				}
			][e]);
		}
		for (let e of [...i].sort((e, t) => e.act - t.act)) {
			if (e.type === S && !this.anchored) continue;
			let t = A(e), n = e.act > 0, r = e.x, i = e.y, o = this.frameImage(e);
			if (o) {
				let { w: a, h: s } = this.frameSize(e);
				o.container.visible = !0, o.container.position.set(r, i), o.container.alpha = e.a, o.sprite.scale.set(Math.max(a / o.texture.width, s / o.texture.height));
				let l = e === this.selected || e === this.hover, u = k(t, j(e, n), n ? 62 : 42);
				if (E(e.type)) {
					let t = o.texture.height > o.texture.width;
					o.sprite.anchor.set(.5, t ? .4 : .5), o.mask.clear().circle(0, 0, a / 2).fill(16777215), c.circle(r, i, a / 2).stroke({
						width: 2.5,
						color: u,
						alpha: e.a
					}), l && c.circle(r, i, a / 2 + 3).stroke({
						width: 1.5,
						color: 16777215,
						alpha: e.a
					});
					continue;
				}
				o.sprite.anchor.set(.5);
				let d = Math.min(8, s / 5);
				o.mask.clear().roundRect(-a / 2, -s / 2, a, s, d).fill(16777215), c.roundRect(r - a / 2, i - s / 2, a, s, d).stroke({
					width: 2.5,
					color: u,
					alpha: e.a
				}), l && c.roundRect(r - a / 2 - 3, i - s / 2 - 3, a + 6, s + 6, d + 2).stroke({
					width: 1.5,
					color: 16777215,
					alpha: e.a
				});
			} else {
				if (e.linear && e.type !== S) {
					let a = Math.max(e.r * 2, e.bx1 - e.bx0 + e.r * 2);
					c.roundRect(r - a / 2, i - e.r, a, e.r * 2, e.r).fill({
						color: k(t, j(e, n), n ? 62 : 42),
						alpha: e.a * .85
					});
				} else if (e.type === S) {
					let t = k(0, j(e, n), n ? 60 : 40);
					n && c.circle(r, i, e.r + 6).fill({
						color: k(0, 90, 55),
						alpha: .14
					}), c.circle(r, i, e.r + 1.5).fill({
						color: 725024,
						alpha: e.a
					}).stroke({
						width: 2.2,
						color: t,
						alpha: e.a
					}), c.circle(r, i, Math.max(1.6, e.r * .38)).fill({
						color: t,
						alpha: e.a
					});
				} else if (w(e.type)) {
					let t = e === a ? this.topG : c, o = this.bb(e), s = n ? 15659252 : 9080988, l = r - o.w / 2, u = i + o.h / 2;
					if (o.dot) {
						t.circle(r, i, 4.5).fill({
							color: s,
							alpha: e.a
						}), (e === this.selected || e === this.hover) && t.circle(r, i, 7).stroke({
							width: 1.5,
							color: 16777215,
							alpha: .9
						});
						continue;
					}
					let d = Math.min(1, e.a * 4), f = [
						l + 9,
						u - 1,
						l + 3,
						u + 7,
						l + 19,
						u - 1
					];
					t.roundRect(l, i - o.h / 2, o.w, o.h, 9).fill({
						color: 725024,
						alpha: d
					}), t.poly(f).fill({
						color: 725024,
						alpha: d
					}), t.roundRect(l, i - o.h / 2, o.w, o.h, 9).fill({
						color: s,
						alpha: e.a
					}), t.poly(f).fill({
						color: s,
						alpha: e.a
					}), (e === this.selected || e === this.hover) && t.roundRect(l - 2.5, i - o.h / 2 - 2.5, o.w + 5, o.h + 5, 11).stroke({
						width: 1.5,
						color: 16777215,
						alpha: .9
					});
					continue;
				} else n && e.a > .5 && c.circle(r, i, e.r + 5).fill({
					color: k(t, 90, 64),
					alpha: .12
				}), c.circle(r, i, e.r).fill({
					color: k(t, j(e, n), n ? e.type === S ? 86 : 62 : 42),
					alpha: e.a
				});
				(e === this.selected || e === this.hover) && c.circle(r, i, e.r + 2.5).stroke({
					width: 1.5,
					color: 16777215,
					alpha: .9
				});
			}
		}
		this.drawLabels(i, a, o);
	}
	drawLabels(e, t, n) {
		let r = this.world.scale.x, a = [], o = [];
		if (this.anchored) for (let e of this.tps) e && e.act && o.push({
			n: e,
			s: String(e.timeIndex + 1)
		});
		for (; this.labelPool.length < o.length;) {
			let e = new i({
				text: "",
				style: {
					fontFamily: "Segoe UI",
					fontSize: 11,
					fill: 15001844
				},
				resolution: 2
			});
			e.anchor.set(.5, .5), this.labels.addChild(e), this.labelPool.push(e);
		}
		this.labelPool.forEach((e, t) => {
			let n = o[t];
			if (e.visible = !!n, !n) return;
			e.text !== n.s && (e.text = n.s), e.scale.set(1 / r);
			let i = n.n.x, s = n.n.y + 20 / r;
			e.position.set(i, s), e.alpha = .8, a.push({
				x: i,
				y: s,
				w: e.width + 10 / r,
				h: e.height + 4 / r
			});
		});
		let s = (e) => e.type !== S && !w(e.type) && !!e.label, c = (e) => {
			let t = e.x * r + this.world.x, n = e.y * r + this.world.y;
			return t > -40 && t < this.W + 40 && n > -20 && n < this.H + 20;
		}, l = [];
		if (t) {
			s(t) && l.push(t);
			for (let e of n) {
				let n = this.nodes.get(e);
				n && n !== t && s(n) && this.visible(n) && l.push(n);
			}
		} else l.push(...e.filter((e) => s(e) && e.act));
		let u = l.filter((e) => e === t || c(e)).sort((e, n) => Number(n === t) - Number(e === t) || n.r - e.r).slice(0, 160), d = Math.max(1, ...u.filter((e) => e !== t).map((e) => e.r)), f = this._titleText ??= /* @__PURE__ */ new Map(), p = this._titleFree ??= [], m = /* @__PURE__ */ new Set(), h = u.map((e) => {
			let n = f.get(e.id);
			n || (n = p.pop() ?? new i({
				text: "",
				style: {
					fontFamily: "Segoe UI",
					fontSize: 11,
					fill: 15001844
				},
				resolution: 2
			}), n.parent || (n.anchor.set(.5, .5), this.labels.addChild(n)), f.set(e.id, n)), m.add(e.id);
			let a = e.label.length > 30 ? e.label.slice(0, 29) + "…" : e.label, o = e.r / d, s = e === t || o > .6 ? 15 : o > .3 ? 13 : 11;
			n.text !== a && (n.text = a), n.style.fontSize !== s && (n.style.fontSize = s), n.scale.set(1 / r);
			let c = n.width + 10 / r, l = n.height + 4 / r, u = e.x, h = e.y - (this.frameImages.get(e.id)?.texture ? this.frameSize(e).h / 2 : e.r) - l / 2 - 3 / r;
			return {
				n: e,
				t: n,
				x: u,
				y: h,
				w: c,
				h: l
			};
		});
		for (let [e, t] of f) m.has(e) || (t.visible = !1, f.delete(e), p.push(t));
		let g = new Set((t ? h : h.slice(0, 16)).map((e) => e.n)), _ = !1;
		for (let t of e) {
			if (w(t.type)) {
				let e = this.bb(t);
				t.lw !== e.w / 2 && (t.lw = e.w / 2, t.lh = 0, _ = !0);
				continue;
			}
			let e = g.has(t) ? h.find((e) => e.n === t) : null, n = e ? e.w / 2 : 0, r = e ? e.h + 9 : 0;
			(Math.abs((t.lw ?? 0) - n) > 4 || Math.abs((t.lh ?? 0) - r) > 4) && (t.lw = n, t.lh = r, _ = !0);
		}
		_ && (this.selected || !this.hover) && (this.refreshCollide(), this.reheat(.12));
		let v = this.leaderG.clear(), y = 3 / r;
		for (let e of h) a.some((t) => Math.abs(t.x - e.x) < (t.w + e.w) / 2 + y && Math.abs(t.y - e.y) < (t.h + e.h) / 2 + y) && e.n !== t ? e.t.visible = !1 : (a.push(e), e.t.visible = !0, e.t.position.set(e.x, e.y), e.t.alpha = t && e.n !== t && !n.has(e.n.id) ? .25 : 1, v.roundRect(e.x - e.w / 2, e.y - e.h / 2, e.w, e.h, 4 / r).fill({
			color: 725024,
			alpha: t ? .78 : .55
		}));
		let b = this._bubbleText ??= [], x = e.filter((e) => w(e.type) && e.a > .15);
		for (; b.length < x.length;) {
			let e = new i({
				text: "",
				style: {
					fontFamily: "Segoe UI",
					fontSize: 10,
					fill: 1448226,
					wordWrap: !0,
					breakWords: !0,
					wordWrapWidth: 162.79999999999998,
					lineHeight: 13
				},
				resolution: 3
			});
			e.anchor.set(.5, .5), this.labels.addChild(e), b.push(e);
		}
		b.forEach((e, r) => {
			let i = x[r];
			if (e.visible = !!i, !i) return;
			if (i === t) {
				e.visible = !1;
				return;
			}
			let a = this.bb(i);
			a.dot ? e.visible = !1 : (e.text !== a.L && (e.text = a.L), e.style.wordWrapWidth = a.w - 10, e.style.fontSize !== a.fs && (e.style.fontSize = a.fs, e.style.lineHeight = a.lh), e.position.set(i.x, i.y), e.alpha = i.a * (t && i !== t && !n.has(i.id) ? .35 : 1));
		});
		let C = this.topText;
		if (C.visible = !1, t && w(t.type)) {
			let e = this.bb(t);
			e.dot || (C.visible = !0, C.text !== e.L && (C.text = e.L), C.style.wordWrapWidth = e.w - 10, C.style.fontSize = e.fs, C.style.lineHeight = e.lh, C.position.set(t.x, t.y), C.alpha = 1);
		}
	}
	toWorld(e) {
		let t = this.app.canvas.getBoundingClientRect();
		return {
			x: (e.clientX - t.left - this.world.x) / this.world.scale.x,
			y: (e.clientY - t.top - this.world.y) / this.world.scale.y
		};
	}
	hit(e) {
		let t = null, n = Infinity;
		for (let r of this.sim.nodes()) {
			if (r.type === S && !this.anchored) continue;
			let i = Math.hypot(r.x - e.x, r.y - e.y);
			if (this.frameImages.get(r.id)?.container.visible) {
				let { w: t, h: n } = this.frameSize(r);
				Math.abs(r.x - e.x) <= t / 2 + 3 && Math.abs(r.y - e.y) <= n / 2 + 3 && (i = 0);
			}
			if (r.linear && r.type !== S && Math.abs(r.y - e.y) < r.r + 4 && e.x >= r.bx0 - r.r && e.x <= r.bx1 + r.r && (i = 0), w(r.type)) {
				let t = this.bb(r);
				Math.abs(r.x - e.x) <= t.w / 2 + 3 && Math.abs(r.y - e.y) <= t.h / 2 + 3 && (i = 0);
			}
			i < r.r + 6 / this.world.scale.x && i < n && (t = r, n = i);
		}
		return t;
	}
	bindInput() {
		let e = this.app.canvas, t = null;
		e.addEventListener("pointerdown", (n) => {
			let r = this.hit(this.toWorld(n));
			t = {
				x: n.clientX,
				y: n.clientY,
				wx: this.world.x,
				wy: this.world.y,
				moved: !1,
				node: r && !r.linear ? r : null
			}, this.nodeDragActive = !!t.node, e.setPointerCapture(n.pointerId);
		}), e.addEventListener("pointermove", (n) => {
			if (!t) {
				this._mouse = this.toWorld(n), this.reheat(.03);
				let t = this.hit(this.toWorld(n));
				t !== this.hover && (this.hover = t, e.style.cursor = t ? "pointer" : "default");
				return;
			}
			let r = n.clientX - t.x, i = n.clientY - t.y;
			if (Math.abs(r) + Math.abs(i) > 3 && (t.moved = !0), t.node && t.moved) {
				this.userLayoutChange();
				let e = this.toWorld(n);
				t.node.fx = e.x, t.node.fy = e.y, this.reheat(.15);
			}
		}), e.addEventListener("pointerup", (e) => {
			t?.node && (t.node.fx = void 0, t.node.fy = void 0), this.nodeDragActive = !1, t?.node && t.moved && (this.userLayoutChange(), this.reheat(.15)), t && !t.moved && this.select(this.hit(this.toWorld(e))), t = null, this.opts.onViewChange?.();
		}), e.addEventListener("pointercancel", () => {
			t?.node && (t.node.fx = t.node.fy = void 0, this.userLayoutChange(), this.reheat(.15)), this.nodeDragActive = !1, t = null;
		}), e.addEventListener("pointerleave", () => {
			this.hover = null, this._mouse = null;
		}), e.addEventListener("wheel", (e) => {
			e.preventDefault(), this.glide(e);
		}, { passive: !1 });
		let n = (e) => {
			let t = this.el.track.getBoundingClientRect();
			return (e.clientX - t.left) / t.width * Math.max(this.tps.length - 1, 1);
		}, r = !1;
		this.el.bar.addEventListener("pointerdown", (e) => {
			r = this.timelineDragActive = !0, this.el.bar.setPointerCapture(e.pointerId), this.setWindow(n(e));
		});
		let i = (e) => e.pointerType === "mouse" && !(e.buttons & 1);
		this.el.bar.addEventListener("pointermove", (e) => {
			r && (i(e) ? a() : this.setWindow(n(e)));
		});
		let a = () => {
			r = this.timelineDragActive = !1, this.keepLayout || (this.userLayoutChange(), this.reheat(.18));
		}, o = () => {
			r && a();
		}, s = null;
		this.el.win.addEventListener("pointerdown", (e) => {
			e.stopPropagation(), e.preventDefault();
			let [t, r] = this.windowRange();
			s = {
				mode: e.target.dataset?.winEdge ?? "move",
				pointer: n(e),
				lo: t,
				hi: r,
				center: this.center
			}, this.timelineDragActive = !0, this.el.win.setPointerCapture(e.pointerId);
		}), this.el.win.addEventListener("pointermove", (e) => {
			if (!s) return;
			if (i(e)) {
				c();
				return;
			}
			let t = Math.round(n(e) - s.pointer), r = Math.max(0, this.tps.length - 1);
			if (s.mode === "move") {
				this.setWindow(s.center + t);
				return;
			}
			let a = s.mode === "l" ? Math.max(0, Math.min(s.hi, s.lo + t)) : s.lo, o = (s.mode === "r" ? Math.max(s.lo, Math.min(r, s.hi + t)) : s.hi) - a + 1;
			this.setWindow(a + Math.floor((o - 1) / 2), o);
		});
		let c = () => {
			s && (s = null, a());
		};
		this.el.win.addEventListener("pointerup", c), this.el.win.addEventListener("pointercancel", c), this.el.win.addEventListener("lostpointercapture", c), this.el.bar.addEventListener("pointerup", a), this.el.bar.addEventListener("pointercancel", a), this.el.bar.addEventListener("lostpointercapture", o), this.el.bar.addEventListener("wheel", (e) => {
			e.preventDefault(), this.glide(e);
		}, { passive: !1 }), this.el.toggle.addEventListener("click", () => this.setPanelOpen(!this.panelOpen)), this.el.span.addEventListener("input", () => this.setWindow(this.center, Number(this.el.span.value))), this.el.vis.addEventListener("scroll", () => this.opts.onViewChange?.(), !0), this.el.detail.addEventListener("scroll", () => this.opts.onViewChange?.(), !0), window.addEventListener("keydown", (e) => {
			let t = e.target.tagName;
			t !== "INPUT" && t !== "TEXTAREA" && (e.key === "ArrowRight" && this.setWindow(this.center + 1), e.key === "ArrowLeft" && this.setWindow(this.center - 1), e.key === "ArrowUp" && this.setWindow(this.center, this.span + 1), e.key === "ArrowDown" && this.setWindow(this.center, this.span - 1), e.key === "Escape" && !this.renameBusy && this.select(null));
		}), this.el.vis.addEventListener("click", (e) => {
			let t = e.target.closest("[data-pick]");
			if (t) {
				let e = this.nodes.get(t.dataset.pick);
				e && this.select(e);
				return;
			}
			let n = e.target.closest("[data-act]");
			if (!n) return;
			let { act: r, key: i = "" } = n.dataset, a = (e) => e.has(i) ? e.delete(i) : e.add(i);
			r === "level" && a(this.hiddenLevels), r === "type" && a(this.hiddenTypes), r === "node" && a(this.hiddenNodes), r === "solo" && a(this.solo), r === "fold" ? (a(this.open), this.renderVis(), this.opts.onViewChange?.()) : (r === "tps" && (this.anchored = !this.anchored), r === "reset" && (this.hiddenLevels.clear(), this.hiddenTypes.clear(), this.hiddenNodes.clear(), this.solo.clear(), this.anchored = !0), this.userLayoutChange(), this.commit(.5), this.opts.onViewChange?.());
		}), this.el.detail.addEventListener("submit", (e) => {
			e.target.matches("[data-rename-form]") && (e.preventDefault(), this.saveRename());
		}), this.el.detail.addEventListener("keydown", (e) => {
			e.key === "Escape" && e.target.matches("[data-rename-input]") && (e.stopPropagation(), this.renameBusy || this.endRename());
		}), this.el.detail.addEventListener("click", (e) => {
			let t = e.target.closest("[data-rename-act]");
			if (t) {
				t.dataset.renameAct === "edit" && this.selected && !this.renameBusy && this.startRename(), t.dataset.renameAct === "cancel" && !this.renameBusy && this.endRename();
				return;
			}
			let n = e.target.closest("[data-node]");
			if (!n) return;
			let r = this.nodes.get(n.dataset.node);
			r?.type === S && this.setWindow(r.timeIndex), this.select(r ?? null);
		});
	}
	gTarget = null;
	gPos = 0;
	gRaf = 0;
	glide(e) {
		let t = e.deltaY || e.deltaX, n = e.deltaMode === 1 ? 1 : e.deltaMode === 2 ? 10 : 1 / 60, r = Math.max(0, this.tps.length - 1);
		if (this.gTarget === null && (this.gTarget = this.center, this.gPos = this.center), this.gTarget = Math.max(0, Math.min(r, this.gTarget + Math.max(-3, Math.min(3, t * n)))), !this.gRaf) {
			let e = () => {
				let t = this.gTarget;
				this.gPos += (t - this.gPos) * .18;
				let n = Math.round(this.gPos), r = this.center;
				n !== r && this.setWindow(r + Math.sign(n - r)), Math.abs(t - this.gPos) < .02 && Math.round(t) === this.center ? (this.gRaf = 0, this.gTarget = null) : this.gRaf = requestAnimationFrame(e);
			};
			this.gRaf = requestAnimationFrame(e);
		}
	}
	select(e) {
		e !== this.selected && this.clearDetailScrollRestore(), this.selected = e, this.renderDetail(), this.renderVis(), this.reheat(e ? .35 : .15), this.opts.onSelect?.(e ? {
			id: e.id,
			type: e.type,
			index: e.timeIndex
		} : null), this.opts.onViewChange?.();
	}
	stats() {
		return {
			nodes: this.nodes.size - this.tps.length,
			edges: this.links.length,
			timepoints: this.tps.length
		};
	}
	captureView() {
		let [e] = this.windowRange(), t = this.selected?.type === S && this.inWindow(this.selected.timeIndex) ? this.selected : this.tps[this.center] ?? this.tps[e];
		return {
			version: 1,
			center: this.center,
			centerId: this.tps[this.center]?.id,
			span: this.span,
			windowStart: e,
			anchored: this.anchored,
			selected: this.selected?.id ?? null,
			settled: this.keepLayout && (this.sim?.alpha() ?? 1) === 0,
			...t ? { anchor: {
				timepoint: t.id,
				offset: t.timeIndex - e
			} } : {},
			camera: {
				x: this.world.x,
				y: this.world.y,
				scale: this.world.scale.x
			},
			viewport: {
				width: this.W,
				height: this.H
			},
			panelOpen: this.panelOpen,
			detailScroll: this.detailScrollTarget(),
			tracksScroll: this.el.vis.scrollTop,
			trackListScroll: Object.fromEntries([...this.el.vis.querySelectorAll("[data-scroll-key]")].map((e) => [e.dataset.scrollKey, e.scrollTop])),
			hiddenLevels: [...this.hiddenLevels],
			hiddenTypes: [...this.hiddenTypes],
			hiddenNodes: [...this.hiddenNodes],
			solo: [...this.solo],
			expanded: [...this.open],
			layout: [...this.nodes.values()].filter((e) => !e.linear && this.visible(e) && this.inScope(e) && Number.isFinite(e.x) && Number.isFinite(e.y)).slice(0, 500).map((e) => ({
				id: e.id,
				x: e.x,
				y: e.y,
				...this.labOff.get(e.id)
			}))
		};
	}
	selectById(e) {
		if (e == null) return this.select(null), !0;
		let t = this.nodes.get(e);
		return !t || !this.inScope(t) ? !1 : (this.select(t), !0);
	}
	setRadial(e) {
		this.anchored !== !e && (this.anchored = !e, this.userLayoutChange(), this.commit(.5), this.opts.onViewChange?.());
	}
	setVisibility(e) {
		e.solo && (this.solo = new Set(e.solo)), e.hideLevels && (this.hiddenLevels = new Set(e.hideLevels)), e.hideTypes && (this.hiddenTypes = new Set(e.hideTypes)), e.hideNodes && (this.hiddenNodes = new Set(e.hideNodes)), this.userLayoutChange(), this.commit(.3), this.opts.onViewChange?.();
	}
	snapshot() {
		let [e, t] = this.windowRange(), n = [...this.nodes.values()].filter((e) => e.type !== S && this.inScope(e) && this.visible(e)), r = {};
		for (let e of n) r[e.type] = (r[e.type] ?? 0) + 1;
		let i = [...n].sort((e, t) => (t.sdeg ?? 0) - (e.sdeg ?? 0)).slice(0, 10).map((e) => ({
			id: e.id,
			type: e.type,
			label: e.label,
			weight: e.sdeg ?? 0
		}));
		return {
			window: {
				lo: e,
				hi: t,
				span: this.span,
				of: this.tps.length
			},
			mode: this.anchored ? "anchored" : "radial",
			selected: this.selected ? {
				id: this.selected.id,
				type: this.selected.type,
				label: this.selected.label,
				neighbours: this.scopedNeighbours(this.selected).size
			} : null,
			inScope: n.length,
			byType: r,
			heaviest: i,
			totals: this.stats(),
			settled: (this.sim?.alpha() ?? 0) < .01,
			visibility: {
				solo: [...this.solo],
				hideLevels: [...this.hiddenLevels],
				hideTypes: [...this.hiddenTypes]
			}
		};
	}
	listNodes(e = !0) {
		return [...this.nodes.values()].filter((t) => t.type !== S && (!e || this.inScope(t))).map((e) => ({
			id: e.id,
			type: e.type,
			label: e.label
		}));
	}
	updatePanelMode() {
		let e = !!this.selected;
		this.el.vis.hidden = e, this.el.detail.hidden = !e, this.el.sidebar.dataset.hasSelection = String(e);
	}
	setPanelOpen(e, t = !0) {
		let n = this.root.querySelector("[data-layout]"), r = n.style.transition;
		t || (n.style.transition = "none"), this.panelOpen = e, this.root.dataset.panelOpen = String(e), this.el.toggle.setAttribute("aria-expanded", String(e)), this.el.toggle.setAttribute("aria-label", `${e ? "Hide" : "Show"} graph sidebar`), this.el.toggle.setAttribute("title", `${e ? "Hide" : "Show"} graph sidebar`), this.el.sidebar.setAttribute("aria-hidden", String(!e)), this.el.sidebar.toggleAttribute("inert", !e), this.el.toggle.querySelector("[data-chevron]")?.classList.toggle("rotate-180", e), t || (n.getBoundingClientRect(), n.style.transition = r), this.opts.onViewChange?.();
	}
	barMotion = [];
	renderBar(e = !0) {
		for (let e of this.barMotion) e.stop();
		this.barMotion = [];
		let t = this.tps.length;
		if (!t) {
			this.el.win.style.opacity = "0";
			return;
		}
		let n = this.el.track.getBoundingClientRect(), r = this.el.bar.getBoundingClientRect(), i = (e) => n.left - r.left + e / Math.max(t - 1, 1) * n.width, [a, o] = this.windowRange();
		this.el.win.style.opacity = "1";
		let s = {
			type: "spring",
			stiffness: 420,
			damping: 38
		}, c = {
			left: `${i(a) - 6}px`,
			width: `${Math.max(12, i(o) - i(a)) + 12}px`
		};
		e ? this.barMotion = [d(this.el.win, c, s)] : Object.assign(this.el.win.style, c);
		let l = this.stats();
		this.el.hud.style.display = "none", `${l.nodes}${l.edges}${a + 1}${o + 1}${t}`;
	}
	open = /* @__PURE__ */ new Set();
	panelMarkup = /* @__PURE__ */ new WeakMap();
	detailNode;
	pendingDetailScroll;
	clearDetailScrollRestore() {
		this.pendingDetailScroll?.cleanup();
	}
	detailScrollTarget() {
		let e = this.pendingDetailScroll;
		return e && e.node === this.selected ? e.top : this.el.detail.scrollTop;
	}
	restoreDetailScroll(e) {
		this.clearDetailScrollRestore();
		let t = this.el.detail, n = this.selected, r = t.querySelector("img[data-preview]");
		if (t.scrollTop = e, !n || !r || r.complete || e <= 0) return;
		let i = 0, a = [
			"wheel",
			"touchstart",
			"pointerdown",
			"keydown"
		], o = {
			node: n,
			preview: r,
			top: e,
			cleanup: () => {}
		}, s = () => {
			cancelAnimationFrame(i), r.removeEventListener("load", l), r.removeEventListener("error", l);
			for (let e of a) t.removeEventListener(e, c, !0);
			this.pendingDetailScroll === o && (this.pendingDetailScroll = void 0);
		}, c = () => {
			s(), this.opts.onViewChange?.();
		}, l = () => {
			i = requestAnimationFrame(() => {
				if (this.pendingDetailScroll !== o) return;
				let i = this.selected === n && t.contains(r);
				s(), i && (t.scrollTop = Math.min(e, Math.max(0, t.scrollHeight - t.clientHeight))), this.opts.onViewChange?.();
			});
		};
		o.cleanup = s, this.pendingDetailScroll = o, r.addEventListener("load", l, { once: !0 }), r.addEventListener("error", l, { once: !0 });
		for (let e of a) t.addEventListener(e, c, {
			capture: !0,
			passive: !0
		});
	}
	replacePanel(e, t, n = !0) {
		if (this.panelMarkup.get(e) === t) return !1;
		let r = e === this.el.detail ? this.detailScrollTarget() : e.scrollTop, i = e.scrollLeft, a = new Map([...e.querySelectorAll("[data-scroll-key]")].map((e) => [e.dataset.scrollKey, e.scrollTop])), o = document.activeElement instanceof HTMLElement && e.contains(document.activeElement) ? document.activeElement : null, s = o ? [
			"data-pick",
			"data-node",
			"data-act",
			"data-key"
		].filter((e) => o.hasAttribute(e)).map((e) => `[${e}="${CSS.escape(o.getAttribute(e))}"]`).join("") : "";
		if (e === this.el.detail && this.clearDetailScrollRestore(), e.innerHTML = t, this.panelMarkup.set(e, t), n) {
			s && e.querySelector(s)?.focus({ preventScroll: !0 }), e === this.el.detail ? this.restoreDetailScroll(r) : e.scrollTop = r, e.scrollLeft = i;
			for (let t of e.querySelectorAll("[data-scroll-key]")) t.scrollTop = a.get(t.dataset.scrollKey) ?? 0;
		} else e.scrollTop = e.scrollLeft = 0;
		return !0;
	}
	renderVis() {
		this.updatePanelMode();
		let e = {};
		for (let t of this.nodes.values()) if (t.type !== S && t.act > 0) {
			let n = t.level;
			(e[n] ??= {})[t.type] = (e[n][t.type] ?? 0) + 1;
		}
		for (let t of this.nodes.values()) if (t.type !== S) {
			let n = t.level;
			(e[n] ??= {})[t.type] ??= 0;
		}
		let t = (e) => e ? "<svg viewBox=\"0 0 24 24\" class=\"size-4\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\"><path d=\"M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/></svg>" : "<svg viewBox=\"0 0 24 24\" class=\"size-4\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\"><path d=\"M3 3l18 18\"/><path d=\"M10.6 5.1A10 10 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6C3.7 8.4 2 12 2 12s3.5 7 10 7c1.9 0 3.6-.6 5-1.4\"/></svg>", n = (e) => `<button data-act="solo" data-key="${y(e)}" title="Solo (combine several)" class="grid size-6 place-items-center rounded-md text-[11px] font-bold transition-colors ${this.solo.has(e) ? "bg-solo text-ink-900" : "bg-ink-800 text-ink-500 hover:text-ink-100"}">S</button>`, r = (e, n, r) => `<button data-act="${e}" data-key="${y(n)}" title="${r ? "Hide" : "Show"}" class="grid size-6 place-items-center rounded-md transition-colors ${r ? "bg-ink-800 text-ink-100 hover:bg-ink-700" : "bg-transparent text-ink-500 hover:text-ink-300"}">${t(r)}</button>`, i = [...f, ...e.U ? ["U"] : []], a = this.solo.size > 0, o = `
      <div class="mb-2 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[.18em] text-ink-300">Tracks
        <span class="normal-case tracking-normal text-ink-500">in view only</span>
        <button data-act="reset" class="ml-auto normal-case tracking-normal text-focus hover:underline">reset</button></div>
      <div class="space-y-1">
      <div class="flex items-center gap-2 rounded-lg bg-ink-900 px-2 py-1.5">
        <span class="size-6 shrink-0"></span><span class="grid size-3 place-items-center rounded-full border-2 border-[#e5484d]"><span class="size-1 rounded-full bg-[#e5484d]"></span></span><span class="flex-1 font-medium">Time points</span>
        <i class="not-italic tabular-nums text-ink-500">${this.windowRange()[1] - this.windowRange()[0] + 1}</i>
        <span class="size-6"></span>${r("tps", "", this.anchored)}</div>
      ${i.map((t) => {
			let i = Object.entries(e[t] ?? {}).sort(), o = i.reduce((e, [, t]) => e + t, 0), s = m[t];
			if (!i.length) return "";
			let c = !this.hiddenLevels.has(t), l = this.open.has(t);
			return `<div class="rounded-lg bg-ink-900 ${(a ? this.solo.has(t) || i.some(([e]) => this.solo.has(e)) : c) ? "" : "opacity-50"}">
          <div class="flex items-center gap-2 px-2 py-1.5">
            <button data-act="fold" data-key="${t}" title="${l ? "Collapse" : "Expand"} node types" class="grid size-6 shrink-0 place-items-center rounded-md border transition-colors ${l ? "border-focus/60 bg-focus/15 text-focus" : "border-ink-700 bg-ink-800 text-ink-300 hover:border-ink-500 hover:text-ink-100"}">
              <svg viewBox="0 0 24 24" class="size-4 transition-transform duration-200 ${l ? "rotate-90" : ""}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg></button>
            <span class="size-2.5 rounded-full" style="background:hsl(${s} 75% 60%)"></span>
            <button data-act="fold" data-key="${t}" class="flex-1 truncate text-left font-medium">${t === "U" ? "Unassigned" : `${t} · ${p[t]}`}</button>
            <i class="not-italic tabular-nums ${o ? "text-ink-300" : "text-ink-500"}">${o}</i>${n(t)}${r("level", t, c)}
          </div>
          ${l ? `<div class="space-y-0.5 pb-1.5 pl-8 pr-2">${i.map(([e, i]) => {
				let o = c && !this.hiddenTypes.has(e), s = this.open.has("t:" + e), l = s ? [...this.nodes.values()].filter((t) => t.type === e && t.act > 0).sort((e, t) => (t.sdeg ?? 0) - (e.sdeg ?? 0) || e.label.localeCompare(t.label)) : [];
				return `<div class="flex items-center gap-2 rounded-md px-1 py-0.5 hover:bg-ink-800 ${(a ? this.solo.has(e) || this.solo.has(t) : o) ? "" : "opacity-50"}">
              <button data-act="fold" data-key="t:${y(e)}" title="${s ? "Hide" : "Show"} each ${y(g(e))}" class="grid size-5 shrink-0 place-items-center rounded text-ink-400 hover:text-ink-100"><svg viewBox="0 0 24 24" class="size-3.5 transition-transform duration-200 ${s ? "rotate-90" : ""}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg></button>
              <span class="size-2 rounded-full" style="background:hsl(${v(e)} 80% 62%)"></span><button data-act="fold" data-key="t:${y(e)}" class="flex-1 truncate text-left capitalize">${y(g(e))}</button>
              <i class="not-italic tabular-nums ${i ? "text-ink-300" : "text-ink-500"}">${i}</i>${n(e)}${r("type", e, o)}</div>
            ${s ? `<div data-scroll-key="${y(e)}" class="ml-6 max-h-56 space-y-px overflow-y-auto border-l border-ink-700 pl-2">${l.length ? l.map((i) => {
					let s = o && !this.hiddenNodes.has(i.id), c = this.selected?.id === i.id;
					return `<div class="flex items-center gap-1.5 rounded px-1 py-px ${c ? "bg-focus/15" : "hover:bg-ink-800"} ${(a ? this.solo.has(i.id) || this.solo.has(e) || this.solo.has(t) : s) ? "" : "opacity-50"}">
                <button data-pick="${y(i.id)}" title="Select" class="flex-1 truncate text-left text-[11px] ${c ? "text-focus" : "text-ink-200"}">${y(i.label)}</button>
                <i class="not-italic tabular-nums text-[10px] text-ink-500" title="connections">${i.sdeg ?? 0}</i>${n(i.id)}${r("node", i.id, s)}</div>`;
				}).join("") : "<div class=\"px-1 py-0.5 text-[11px] text-ink-500\">none in view</div>"}</div>` : ""}`;
			}).join("")}</div>` : ""}
        </div>`;
		}).join("")}</div>`;
		this.replacePanel(this.el.vis, o);
	}
	renaming = null;
	renameBusy = !1;
	renameError = "";
	titleHtml(e) {
		let t = `<div class="mt-1 text-[15px] font-semibold leading-snug">${y(e.label)}</div>`;
		if (!this.opts.onRename || e.type === S) return t;
		if (this.renaming !== e.id) return `<div class="mt-1 flex items-start gap-1.5"><div class="min-w-0 flex-1 text-[15px] font-semibold leading-snug">${y(e.label)}</div>
        <button type="button" data-rename-act="edit" aria-label="Rename ${y(e.label)}" title="Rename" class="mt-0.5 shrink-0 rounded p-1 text-ink-300 hover:bg-ink-800 hover:text-ink-100"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/></svg></button></div>`;
		let n = this.renameBusy ? " disabled" : "";
		return `<form data-rename-form class="mt-1" novalidate>
        <input data-rename-input aria-label="New name" maxlength="120" value="${y(e.label)}"${this.renameBusy ? " readonly" : ""} class="w-full rounded border border-ink-500 bg-ink-900 px-2 py-1 text-[15px] font-semibold text-ink-100 outline-none focus:border-ink-100">
        <div class="mt-1.5 flex items-center gap-1.5">
          <button type="submit" data-rename-act="save"${n} class="rounded bg-ink-100 px-2.5 py-0.5 text-[12px] font-semibold text-ink-900 disabled:opacity-60">${this.renameBusy ? "Saving…" : "Save"}</button>
          <button type="button" data-rename-act="cancel"${n} class="rounded border border-ink-700 px-2.5 py-0.5 text-[12px] text-ink-300 hover:border-ink-300">Cancel</button>
        </div>
        ${this.renameError ? `<div role="alert" class="mt-1 text-[12px] text-red-300">${y(this.renameError)}</div>` : ""}
      </form>`;
	}
	startRename() {
		this.renaming = this.selected.id, this.renameError = "", this.renderDetail();
		let e = this.el.detail.querySelector("[data-rename-input]");
		e?.focus(), e?.select();
	}
	endRename() {
		this.renaming = null, this.renameError = "", this.renderDetail();
	}
	async saveRename() {
		let e = this.selected, t = this.el.detail.querySelector("[data-rename-input]");
		if (!e || !t || this.renameBusy || !this.opts.onRename) return;
		let n = t.value.replace(/\s+/g, " ").trim();
		if (!n || n === e.label) return this.endRename();
		this.renameBusy = !0, this.renameError = "", this.renderDetail();
		try {
			await this.opts.onRename({
				id: e.id,
				type: e.type,
				label: e.label
			}, n), e.label = n, this.renaming = null, this.renameBusy = !1, this.renderDetail(), this.renderVis(), this.opts.onViewChange?.();
		} catch (e) {
			this.renameBusy = !1, this.renameError = e?.message || "The name could not be saved.", this.renderDetail();
			let t = this.el.detail.querySelector("[data-rename-input]");
			t && (t.value = n, t.focus());
		}
	}
	renderDetail() {
		this.pendingDetailScroll?.node !== this.selected && this.clearDetailScrollRestore(), this.renaming && this.renaming !== this.selected?.id && !this.renameBusy && (this.renaming = null, this.renameError = ""), this.updatePanelMode();
		let e = this.selected;
		if (!e) {
			this.replacePanel(this.el.detail, "", !1), this.detailNode = void 0;
			return;
		}
		let t = [...this.scopedNeighbours(e)].map((e) => this.nodes.get(e)), n = {};
		for (let e of t) (n[e.type] ??= []).push(e);
		let r = (n[S] ?? []).sort((e, t) => e.timeIndex - t.timeIndex);
		delete n[S];
		let i = A(e), a = Object.entries(e.props ?? {}).filter(([e, t]) => t != null && !x(e, t)), o = (e) => Array.isArray(e) ? e.map(o).join(" · ") : typeof e == "object" ? JSON.stringify(e, null, 2) : String(e), s = `
      ${e.thumbnail_url ? `<img data-preview src="${y(e.thumbnail_url)}" alt="${y(e.label)} preview" class="mb-3 max-h-56 w-full rounded-lg border border-ink-700 bg-ink-900 object-contain">` : ""}
      ${e.media?.length ? `
        <section class="mb-4" aria-label="Linked media">
          <div class="mb-2 text-[10px] font-bold uppercase tracking-[.18em] text-ink-300">Media · ${e.media.length}</div>
          <div data-scroll-key="media-gallery" data-media-gallery class="grid max-h-72 grid-cols-2 gap-2 overflow-y-auto pr-1">
            ${e.media.map((e) => `<figure class="min-w-0 rounded-lg border border-ink-700 bg-ink-900/60 p-1">
              <img src="${y(e.thumbnail_url)}" alt="${y(e.label || e.role)}" loading="lazy" class="h-28 w-full rounded-md object-contain" data-media-id="${y(e.media_id)}">
              <figcaption class="mt-1 truncate px-1 text-[10px] text-ink-300" title="${y(e.label || e.role)}">${y(e.label || e.role)}</figcaption>
              ${e.time_point ? `<button data-node="${y(e.time_point)}" class="px-1 text-[9px] text-focus hover:underline">Time point ${(this.nodes.get(e.time_point)?.timeIndex ?? 0) + 1}</button>` : ""}
              ${e.section === "profile" ? "<span class=\"block px-1 text-[9px] text-ink-400\">Profile reference</span>" : ""}
            </figure>`).join("")}
          </div>
        </section>` : ""}
      <div class="text-[10px] font-bold uppercase tracking-[.18em]" style="color:hsl(${i} 80% 72%)">${e.type === S ? "Time point " + (e.timeIndex + 1) : y(e.level + " · " + g(e.type))}</div>
      ${this.titleHtml(e)}
      <div class="mt-1 text-ink-300">${t.length} connections${e.type === S ? "" : ` · in ${r.length} time point${r.length === 1 ? "" : "s"}`}</div>
      ${a.length ? `<div class="mt-3 space-y-1">${a.map(([e, t]) => `<div class="flex gap-2 border-b border-ink-700 pb-1"><span class="min-w-16 text-ink-500">${y(e)}</span><span class="min-w-0 flex-1 whitespace-pre-wrap break-words">${y(o(t))}</span></div>`).join("")}</div>` : ""}
      ${b(e.props?.identities, e.media, (e) => {
			let t = this.nodes.get(e)?.timeIndex;
			return t == null ? null : t + 1;
		})}
      ${r.length ? `<div class="mt-4 mb-1 text-[10px] uppercase tracking-[.18em] text-ink-300">Time points</div><div class="flex flex-wrap gap-1">${r.map((e) => `<button data-node="${e.id}" class="min-w-7 rounded-full border px-2 py-0.5 tabular-nums transition-colors ${this.inWindow(e.timeIndex) ? "border-ink-100 bg-ink-100 text-ink-900" : "border-ink-700 text-ink-300 hover:border-ink-300"}">${e.timeIndex + 1}</button>`).join("")}</div>` : ""}
      ${Object.entries(n).map(([e, t]) => `<div class="mt-4 mb-1 flex items-center gap-2 text-[10px] uppercase tracking-[.18em] text-ink-300"><span class="size-2 rounded-full" style="background:hsl(${v(e)} 80% 62%)"></span>${y(g(e))} · ${t.length}</div>
        ${t.slice(0, 40).map((e) => `<button data-node="${e.id}" class="block w-full truncate rounded px-2 py-0.5 text-left hover:bg-ink-800">${y(e.label)}</button>`).join("")}${t.length > 40 ? `<div class="px-2 text-ink-500">+${t.length - 40} more</div>` : ""}`).join("")}`, c = this.renaming === e.id ? this.el.detail.querySelector("[data-rename-input]") : null, l = c && {
			value: c.value,
			focused: document.activeElement === c,
			from: c.selectionStart,
			to: c.selectionEnd
		}, u = this.replacePanel(this.el.detail, s, this.detailNode === e.id);
		this.detailNode = e.id;
		let d = l && u ? this.el.detail.querySelector("[data-rename-input]") : null;
		if (d && l && (d.value = l.value, l.focused && (d.focus(), d.setSelectionRange(l.from, l.to))), u) {
			let e = this.el.detail.querySelector("[data-preview]");
			e?.addEventListener("error", () => e.remove(), { once: !0 });
		}
	}
};
//#endregion
export { M as GraphNavigator, f as LEVELS, m as LEVEL_HUE, p as LEVEL_NAMES, _ as TYPE_HUE, b as castLooksHtml, y as esc, x as hiddenProp, h as levelOf, v as typeHue, g as typeName };
