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
})[e]), b = "TIME_POINT", x = (e) => /(^|\.)BEAT$/.test(e), S = (e) => /(^|\.)dialogue$/i.test(e), C = (e) => /(^|\.)(cast|character)$/i.test(e), w = 28, T = (e, t = w, n = 5.6, r = 13, i = 3) => {
	let a = e.length > t * i ? e.slice(0, t * i - 1) + "…" : e, o = Math.min(i, Math.max(1, Math.ceil(a.length / t)));
	return {
		L: a,
		w: Math.min(a.length, t) * n + 16,
		h: o * r + 10
	};
}, E = (e, t, n) => {
	t /= 100, n /= 100;
	let r = (t) => (t + e / 30) % 12, i = t * Math.min(n, 1 - n), a = (e) => n - i * Math.max(-1, Math.min(r(e) - 3, Math.min(9 - r(e), 1)));
	return Math.round(a(0) * 255) << 16 | Math.round(a(8) * 255) << 8 | Math.round(a(4) * 255);
}, D = (e) => e.type === b ? 0 : v(e.type), O = (e, t) => e.type === b ? t ? 85 : 35 : t ? 82 : 20, k = class _ {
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
	pins = /* @__PURE__ */ new Map();
	ghosts = [];
	boost = !1;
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
          <div data-win title="Drag to move the window, drag an edge to resize it" style="height:14px;background:rgba(92,200,255,.14);border:1px solid rgba(92,200,255,.55);touch-action:none" class="absolute top-1/2 -translate-y-1/2 cursor-grab rounded-full active:cursor-grabbing">
            <div data-win-line style="position:absolute;left:6px;right:6px;top:50%;height:3px;transform:translateY(-50%);border-radius:9999px;background:rgba(92,200,255,.8);pointer-events:none"></div>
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
		}), this.el.stage.appendChild(this.app.canvas), this.world.addChild(this.edgeG, this.frameLayer, this.nodeG, this.leaderG, this.labels, this.topG, this.topText), this.topText.anchor.set(.5, .5), this.app.stage.addChild(this.world), this.sim = l([]).alphaDecay(.035).velocityDecay(.6).alphaMin(.002).force("link", s([]).id((e) => e.id).distance((e) => e.tp ? 0 : 56).strength((e) => e.tp ? 0 : .35)).force("charge", c().strength(-46).distanceMax(240).theta(.9)).force("collide", o((e) => this.collideR(e)).iterations(2)).force("level", u((e) => this.levelY(e)).strength((e) => this.anchored ? S(e.type) ? .3 : /prop/i.test(e.type) ? .5 : .28 : 0)).force("time", (e) => this.timeForce(e)).force("gimbal", () => this.gimbal()), this.measure(), new ResizeObserver(() => {
			let e = [this.W, this.H];
			this.measure(), (e[0] !== this.W || e[1] !== this.H) && (this.userLayoutChange(), this.placeLinear(!0), this.renderBar(!1), this.reheat(.2));
		}).observe(this.el.stage), this.sim.on("end", () => {
			this.nodeDragActive || this.timelineDragActive || (this.releasePins(), this.freezeLayout(), this.opts.onViewChange?.());
		}), this.app.ticker.add(() => this.frame()), this.bindInput(), this.warmUp();
	}
	/** MW patch (viewer-latency): draw every primitive once while the graph is still on its way, so the first real frame does not pay for shader and batch setup. */
	warmUp() {
		this.edgeG.moveTo(0, 0).lineTo(1, 1).stroke({
			width: 1,
			color: 16777215,
			alpha: .01
		}), this.nodeG.circle(-50, -50, 3).fill({
			color: 16777215,
			alpha: .01
		}).roundRect(-60, -60, 8, 8, 2).stroke({
			width: 1,
			color: 16777215,
			alpha: .01
		}).poly([
			-70,
			-70,
			-68,
			-66,
			-66,
			-70
		]).fill({
			color: 16777215,
			alpha: .01
		}), this.topText.text = "Warm", this.topText.position.set(-100, -100);
		let e = new i({
			text: "0123456789",
			style: {
				fontFamily: "Segoe UI",
				fontSize: 11,
				fill: 15001844
			},
			resolution: 2
		});
		e.position.set(-200, -200), this.labels.addChild(e), this.app.render(), this.labels.removeChild(e), e.destroy(), this.edgeG.clear(), this.nodeG.clear(), this.topText.text = "";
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
		cancelAnimationFrame(this.gRaf), this.gRaf = 0, this.gTarget = null, this.gPos = this.center, this.selected = typeof n?.selected == "string" ? this.nodes.get(n.selected) ?? null : null, this.world.position.set(i(n?.camera?.x, 0), i(n?.camera?.y, 0)), this.world.scale.set(Math.max(.1, Math.min(10, i(n?.camera?.scale, 1)))), this.el.span.value = String(this.span), this.el.spanVal.textContent = String(this.span), this.placeLinear(!0), this.commit(0, !0), this.placeLinear(!0);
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
		this.pins.clear(), this.ghosts = [], this.snapAppearance();
		for (let { n: e, fx: t, fy: n } of o) this.pins.set(e, {
			fx: t,
			fy: n
		});
		this.refreshCollide(), this.keepLayout = !1, this.boost = !n && performance.now() + 50, this.sim.alpha(n ? .3 : 1).restart();
		// MW patch (viewer-latency): an opened graph settles within about 20 ms before its first paint, so it opens where it
		// rests instead of moving after it appears; what little is left eases out at low heat.
		{
			let t0 = performance.now();
			do
				this.sim.tick();
			while (performance.now() - t0 < 20 && this.sim.alpha() >= this.sim.alphaMin());
			this.sim.alpha(Math.min(this.sim.alpha(), .04));
		}
		this.restoreDetailScroll(Math.max(0, i(n?.detailScroll, 0))), this.el.vis.scrollTop = Math.max(0, i(n?.tracksScroll, 0));
		for (let e of this.el.vis.querySelectorAll("[data-scroll-key]")) e.scrollTop = Math.max(0, i(n?.trackListScroll?.[e.dataset.scrollKey], 0));
	}
	async sync(e, hint) {
		await this.ready;
		let gone = [];
		let [t] = this.windowRange(), n = this.tps[this.center]?.id, r = this.center - t, i = this.selected?.type === b && this.inWindow(this.selected.timeIndex) ? this.selected.id : n ?? this.tps[t]?.id, a = (i ? this.nodes.get(i)?.timeIndex ?? t : t) - t, o = new Set(this.sim.nodes().map((e) => e.id)), s = new Map(this.sim.nodes().filter((e) => !e.linear).map((e) => [e.id, {
			x: e.x,
			y: e.y,
			fx: e.fx,
			fy: e.fy
		}])), c = this.tps.map((e) => e?.id), l = this.selected?.id, u = new Set([...e.nodes, ...e.timepoints].map((e) => e.id)), d = !1;
		for (let e of this.nodes.keys()) u.has(e) || (gone.push(this.nodes.get(e)), this.releaseFrame(e), this.nodes.delete(e), this.adj.delete(e), this.labOff.delete(e), d = !0, this.selected?.id === e && (this.selected = null), this.hover?.id === e && (this.hover = null));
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
		let m = [], g = !1, retyped = [];
		for (let t of e.nodes) {
			let e = this.nodes.get(t.id);
			e ? (e.type !== t.type && (g = !0, retyped.push(e)), e.linear && !x(t.type) && (e.fx = e.fy = void 0), Object.assign(e, t, {
				level: h(t.type),
				linear: x(t.type),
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
		let [y, S] = this.windowRange();
		(this.center < y || this.center > S) && (this.center = y + Math.max(0, Math.min(S - y, r)));
		// MW patch (viewer-latency): a patch never rebuilds or runs physics synchronously. Existing points keep their
		// place; new points appear at full size at once (Nik 2026-10-24: speed beats a staged reveal); links between points that were
		// already on screen (a binding, a merge) free only those points; the physics then runs one step per frame.
		let fresh = new Set(m), moved = new Set(retyped), now = performance.now(), joined = new Set(), oldTp = new Set(c);
		// A time point that just arrived starts in its column (it was added before the window was known), so it and its
		// points never slide in from the edge.
		this.placeLinear();
		for (let e of this.tps) e && !oldTp.has(e.id) && (e.fx = e.x = e.tx, e.y = e.fy);
		for (let t of gone) {
			if (t.linear || t.type === b) continue;
			let n = hint?.mergedInto?.get(t.id), r = n && n !== t.id ? this.nodes.get(n) : void 0;
			// A name that became a new canonical node: the new node takes the old one's place and look, so it never jumps.
			if (r && fresh.has(r) && !r._seeded) {
				r.x = t.x, r.y = t.y, r.vx = r.vy = 0, r.r = t.r, r.a = t.a, r._seeded = !0, joined.add(r);
				continue;
			}
			// Otherwise a merged name glides into the node that absorbed it; a plain removal fades where it stood.
			t.a > .05 && Number.isFinite(t.x) && (this.ghosts.push({
				x: t.x,
				y: t.y,
				r: t.r,
				a: t.a,
				hue: D(t),
				to: r ?? null,
				t0: now
			}), r && joined.add(r));
		}
		// Links between points that were already on screen free both ends, except the links a merge brings to its survivor.
		for (let t of this.links.slice(_)) t.source.type !== b && t.target.type !== b && !fresh.has(t.source) && !fresh.has(t.target) && !joined.has(t.source) && !joined.has(t.target) && (moved.add(t.source), moved.add(t.target));
		// A new point with no time point in view starts beside the neighbours it already has (time-anchored points are
		// seeded at their time point by commit).
		for (let t of m) {
			if (t.linear || t._seeded) continue;
			let n = 0, r = 0, i = 0, o = !1;
			for (let e of this.adj.get(t.id)) {
				let a = this.nodes.get(e);
				if (a?.type === b) {
					this.anchored && this.inWindow(a.timeIndex) && (o = !0);
					continue;
				}
				a && !fresh.has(a) && Number.isFinite(a.x) && a.r > .5 && (n += a.x, r += a.y, i++);
			}
			!o && i && (t.x = n / i + (Math.random() - .5) * 24, t.y = r / i + (Math.random() - .5) * 24, t.vx = t.vy = 0, t._seeded = !0);
		}
		let tx0 = new Map(this.tps.filter((e) => e && oldTp.has(e.id)).map((e) => [e, e.tx]));
		this.sim.stop(), this.keepLayout = !1, this.settleAt = 0, this.commit(0, !0), this.placeLinear(), this.snapAppearance(), this.refreshCollide(), this.releasePins();
		let shifted = !1;
		for (let [e, t] of tx0) if (t != null && e.act && Math.abs(e.tx - t) > 1) {
			shifted = !0;
			break;
		}
		if (!shifted) for (let e of this.sim.nodes()) e.linear || e.type === b || fresh.has(e) && !joined.has(e) || moved.has(e) || e.fx != null || (this.pins.set(e, {
			fx: e.fx,
			fy: e.fy
		}), e.fx = e.x, e.fy = e.y, e.vx = e.vy = 0);
		// MW patch (viewer-latency): new points settle before they are first drawn, within about 10 ms, while every other
		// point is held; they appear where they rest and stay there. Points a binding moved then ease as before.
		// Speech bubbles already on screen keep their size while the patch settles; the new ones fit around them.
		for (let e of this.sim.nodes()) !fresh.has(e) && e._tier !== void 0 && (e._lock = this._tk + 600);
		let fr = this.sim.nodes().filter((e) => fresh.has(e) && !joined.has(e) && !e.linear);
		if (fr.length) {
			let held = [];
			for (let e of this.sim.nodes()) e.linear || e.type === b || e.fx != null || fr.includes(e) || (held.push(e), e.fx = e.x, e.fy = e.y);
			this.sim.alpha(.6);
			let t0 = performance.now(), k = 0;
			do
				this.sim.tick(), k++;
			while (k < 300 && performance.now() - t0 < 10);
			for (let e of held) e.fx = e.fy = void 0, e.vx = e.vy = 0;
			// Settled new points then stay where they were first drawn, like every other point, until the patch settles.
			for (let e of fr) e.fx == null && (this.pins.set(e, {
				fx: e.fx,
				fy: e.fy
			}), e.fx = e.x, e.fy = e.y), e.vx = e.vy = 0;
			this.sim.alpha(.12);
		}
		this.sim.alpha(Math.max(this.sim.alpha(), fr.length && !moved.size ? .12 : .3)).restart(), l && !this.selected && this.opts.onSelect?.(null);
	}
	/** Give back the positions held still while a patch settled. */
	releasePins() {
		for (let [e, t] of this.pins) e.fx = t.fx, e.fy = t.fy, e.vx = e.vy = 0;
		this.pins.clear();
	}
	addTimepoint(e, t = !1) {
		let n = {
			id: e.id,
			type: b,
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
			linear: x(e.type)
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
			tp: n.type === b || r.type === b
		}), this.adj.get(n.id).add(r.id), this.adj.get(r.id).add(n.id), n.deg++, r.deg++;
		let i = n.type === b ? n : r.type === b ? r : null, a = i === n ? r : n;
		i && !a.linear && a.deg === 1 && (a.x = (i.tx ?? 0) + (Math.random() - .5) * 40, a.y = this.levelY(a) + (Math.random() - .5) * 20), t || this.commit(.25);
	}
	commit(e, t = !1) {
		this.computeActivity();
		let n = [...this.nodes.values()].filter((e) => this.visible(e) && this.inScope(e)), r = new Set(n);
		for (let e of n) if (!e.linear && e.r < .5 && !e._seeded) {
			let t = 0, n = 0;
			for (let r of this.adj.get(e.id)) {
				let e = this.nodes.get(r);
				e.type === b && this.inWindow(e.timeIndex) && (t += e.tx, n++);
			}
			n && (e.x = t / n + (Math.random() - .5) * 30, e.y = this.levelY(e) + (Math.random() - .5) * 20, e.vx = e.vy = 0);
		}
		for (let e of this.nodes.values()) r.has(e) || (e.r = 0, e.a = 0, e._seeded = !1, this.labOff.delete(e.id));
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
			if (e.linear || e.type === b || e.fx != null) continue;
			if (this.anchored && e.tx != null) {
				let t = Math.max(30, Math.min(this.W - 30, e.tx));
				e.x += (t - e.x) * (.05 + Math.min(.2, this.scrollV * .05));
			}
			e.vx *= .9, e.vy *= .85, Math.abs(e.vx) < .05 && (e.vx = 0), Math.abs(e.vy) < .08 && (e.vy = 0);
			let t = S(e.type) ? 1.5 : 1;
			e.vy = Math.max(-1.6 * t, Math.min(1.6 * t, e.vy)), e.vx = Math.max(-n * t, Math.min(n * t, e.vx));
		}
		let r = this.sim.nodes().filter((e) => S(e.type) && e.a > .15);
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
			e?.type === b && (t < 0 || e.timeIndex < t) && (t = e.timeIndex);
		}
		return t;
	}
	bb(e) {
		let t = T(e.label);
		if (!this.anchored) return {
			...t,
			dot: !1,
			fs: 10,
			lh: 13
		};
		let n = T(e.label, 18, 5, 12, 4), r = e;
		if (r._tk !== this._tk && !(r._lock > this._tk)) {
			r._tk = this._tk;
			let i = r._rx ?? e.x, a = r._lane ?? 0, o = Math.min(i - 4, this.W - 4 - i) * 2 + 40;
			for (let t of this.sim.nodes()) {
				let n = t;
				if (t === e || !S(t.type) || (n._lane ?? 0) !== a) continue;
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
		return S(e.type) ? this.bb(e).h / 2 + 4 : e.linear ? 0 : Math.max(e.r + 3, (e.lw ?? 0) * .6, (e.lh ?? 0) + e.r);
	}
	refreshCollide() {
		this.sim.force("collide").radius((e) => this.collideR(e));
	}
	reheat(e) {
		!this.keepLayout && this.sim && this.sim.alpha() < e && this.sim.alpha(e).restart();
	}
	snapAppearance() {
		let e = this.selected ?? this.hover, t = e ? this.scopedNeighbours(e) : null;
		for (let n of this.sim.nodes()) n.r = n.type === b ? mwTpR(n, this) : mwR(n, this), n.a = e && n !== e && !t.has(n.id) ? .12 : n.act ? .95 : .28;
	}
	freezeLayout(e = new Set(this.sim.nodes().map((e) => e.id))) {
		this.keepLayout = !0, this.boost = !1, this.stableIds = e, this.settleAt = 0, this.sim.alpha(0).stop();
		for (let e of this.sim.nodes()) e.vx = e.vy = 0;
	}
	userLayoutChange() {
		for (let e of this.nodes.values()) e._lock = 0;
		this.releasePins(), this.keepLayout = !1, this.stableIds.clear(), this.settleAt = performance.now() + 2500;
	}
	levelY(e) {
		if (e.type === b) return this.tpY;
		if (e.linear) return this.beatY;
		if (!this.anchored) return this.H / 2;
		let t = (this.tpY || this.H - 60) - 40, n = e.type.toLowerCase();
		return 50 + (/location/.test(n) ? .08 : /character|cast/.test(n) ? .34 : /prop/.test(n) ? .88 + ([...e.id].reduce((e, t) => e * 37 + t.charCodeAt(0) | 0, 3) >>> 0) % 1e3 / 1e3 * .06 : /dialogue/.test(n) ? .64 : /action/.test(n) ? .72 + ([...e.id].reduce((e, t) => e * 33 + t.charCodeAt(0) | 0, 5) >>> 0) % 1e3 / 1e3 * .12 : .6) * (t - 50) + (/character|cast/.test(n) ? 40 : 0);
	}
	tpTargetX(e) {
		// MW patch (viewer-latency): a time point keeps its column while the graph grows. Columns are sized for the full
		// window (span), not for the time points that have arrived so far, so a new time point never re-spaces the others.
		let [t, n] = this.windowRange(), r = Math.max(n - t + 1, this.span), i = this.W;
		return e < t ? -24 - (t - e) * 6 : e > n ? i + 24 + (e - n) * 6 : i * (e - t + .5) / r;
	}
	placeLinear(e = !1) {
		for (let t of this.tps) t && (t.tx = this.tpTargetX(t.timeIndex), t.fy = this.tpY, e && (t.fx = t.tx, t.x = t.tx, t.y = t.fy));
	}
	beatSpan(e) {
		let t = Infinity, n = -Infinity;
		for (let r of this.adj.get(e.id)) {
			let e = this.nodes.get(r);
			e.type === b && (t = Math.min(t, e.fx), n = Math.max(n, e.fx));
		}
		return t === Infinity ? [this.W / 2, this.W / 2] : [t, n];
	}
	timeForce(e) {
		let t = new Set(this.sim.nodes()), n = this._mouse;
		if (n) for (let e of t) {
			if (e.linear || e.type === b) continue;
			let t = n.x - e.x, r = n.y - e.y, i = Math.hypot(t, r);
			if (i > 120 || i < 2) continue;
			let a = 1 - i / 120, o = (Math.exp(1.8 * a) - 1) / (Math.E ** 1.8 - 1) * (e === this.hover ? 1 : .28);
			e.vx += t * o * .3, e.vy += r * o * .3;
		}
		let r = [];
		for (let e of t) {
			if (!S(e.type) || !this.anchored) continue;
			let n = null;
			for (let r of this.adj.get(e.id)) {
				let e = this.nodes.get(r);
				e.type === b && this.inWindow(e.timeIndex) ? n = e : C(e.type) && t.has(e);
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
			if (t.linear || S(t.type)) continue;
			let n = 0, r = 0;
			for (let e of this.adj.get(t.id)) {
				let t = this.nodes.get(e);
				if (t.type !== b) continue;
				let i = +!!this.inWindow(t.timeIndex);
				n += (t.fx ?? 0) * i, r += i;
			}
			let i = r ? n / r : this.W / 2, a = this.anchored ? r ? .3 : .08 : .02;
			if (/action/i.test(t.type) && this.anchored) {
				let e = null;
				for (let n of this.adj.get(t.id)) {
					let t = this.nodes.get(n);
					t.type === b && this.inWindow(t.timeIndex) && (!e || t.timeIndex < e.timeIndex) && (e = t);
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
			if (e.type === b) {
				e.act = +!!this.inWindow(e.timeIndex);
				continue;
			}
			let t = 0;
			for (let n of this.adj.get(e.id)) {
				let e = this.nodes.get(n);
				e.type === b && this.inWindow(e.timeIndex) && t++;
			}
			e.act = t;
		}
		for (let e of this.nodes.values()) {
			if (e.type === b) continue;
			let t = 0;
			for (let n of this.adj.get(e.id)) {
				let e = this.nodes.get(n);
				(e.type === b ? e.act : e.act > 0) && t++;
			}
			e.sdeg = t;
		}
	}
	inScope(e) {
		return e.type === b || e.act > 0;
	}
	scopedNeighbours(e) {
		let t = /* @__PURE__ */ new Set();
		for (let n of this.adj.get(e.id)) {
			let e = this.nodes.get(n);
			(e.type === b ? this.inWindow(e.timeIndex) : e.act > 0 && this.visible(e)) && t.add(n);
		}
		return t;
	}
	visible(e) {
		if (/(^|\.)(note|notes|tp_?note|time_?point_?note|explore_note)$/i.test(e.type || "")) return !1; if (/^time_?point_?\d+\s+notes?$/i.test(String(e.label ?? e.name ?? "").trim())) return !1; // MW patch (navigator, 2026-10-28, Nik): time point notes are for the model only
		return e.type === b ? !0 : this.solo.size ? this.solo.has(e.type) || this.solo.has(e.level) || this.solo.has(e.id) : !this.hiddenLevels.has(e.level) && !this.hiddenTypes.has(e.type) && !this.hiddenNodes.has(e.id);
	}
	releaseFrame(e) {
		let t = this.frameImages.get(e);
		t && (this.frameImages.delete(e), t.image.onload = t.image.onerror = null, t.container.destroy({ children: !0 }), t.texture?.destroy(!0));
	}
	frameSize(e) {
		{ const q = mwFrame(e, this); if (q) return q; }
		let t = this.W / Math.max(1, this.span), n = e.type === b ? Math.min(66, Math.max(22, t * .7)) : Math.max(34, e.r * 2), r = e.thumbnail_ratio, i = typeof r == "number" && Number.isFinite(r) && r > 0 ? Math.max(.44, Math.min(2.5, r)) : 16 / 9, a = e.type === b ? 54 : 82, o = Math.max(18, Math.min(n, a * i));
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
		let r = 1 - .84 ** (t / (1e3 / 60)), lk = 1 - .86 ** (t / (1e3 / 60));
		for (let e of this.tps) e && (e.fx += (e.tx - e.fx) * r, e.x = e.fx, e.y = e.fy, Math.abs(e.tx - e.fx) > .5 && this.reheat(.3));
		let i = this.sim.nodes();
		for (let e of i) if (e.linear && e.type !== b) {
			let [t, n] = this.beatSpan(e);
			e.bx0 = t, e.bx1 = n, e.fx = e.x = (t + n) / 2, e.fy = e.y = this.beatY;
		}
		if (n) {
			// MW patch (viewer-latency): settle in slices of about 8 ms per frame, never one long task.
			this.refreshCollide();
			let t = performance.now();
			do
				this.sim.tick();
			while (performance.now() - t < 8 && this.sim.alpha() >= this.sim.alphaMin());
			this.sim.alpha() < this.sim.alphaMin() ? (this.releasePins(), this.freezeLayout(), this.opts.onViewChange?.()) : this.settleAt = e;
		} else if (this.boost && e > this.boost && !this.keepLayout && !this.nodeDragActive && this.sim.alpha() >= this.sim.alphaMin()) {
			// A freshly loaded graph settles faster: extra steps within about 6 ms of each frame.
			let t = performance.now();
			do
				this.sim.tick();
			while (performance.now() - t < 6 && this.sim.alpha() >= this.sim.alphaMin());
		}
		let a = this.selected ?? this.hover, o = a ? this.scopedNeighbours(a) : null;
		for (let e of i) {
			let t = mwR(e, this), n = mwTpR(e, this), r = a && e !== a && !o.has(e.id) ? .12 : e.act ? .95 : .28;
			e.r += ((e.type === b ? n : t) - e.r) * lk, e.a += (r - e.a) * lk;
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
				if (!l.has(n) || !l.has(r) || !this.anchored && t.tp || n.type === b && !n.act || r.type === b && !r.act) continue;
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
			if (e.type === b && !this.anchored) continue;
			let t = D(e), n = e.act > 0, r = e.x, i = e.y, o = this.frameImage(e);
			if (o) {
				let { w: a, h: s } = this.frameSize(e);
				o.container.visible = !0, o.container.position.set(r, i), o.container.alpha = e.a, o.sprite.scale.set(Math.max(a / o.texture.width, s / o.texture.height));
				let l = mwIsCast(e.type) ? Math.min(a, s) / 2 : Math.min(8, s / 5);
				o.mask.clear().roundRect(-a / 2, -s / 2, a, s, l).fill(16777215);
				let u = e === this.selected || e === this.hover, d = E(t, O(e, n), n ? 62 : 42);
				c.roundRect(r - a / 2, i - s / 2, a, s, l).stroke({
					width: 2.5,
					color: d,
					alpha: e.a
				}), u && c.roundRect(r - a / 2 - 3, i - s / 2 - 3, a + 6, s + 6, l + 2).stroke({
					width: 1.5,
					color: 16777215,
					alpha: e.a
				});
			} else {
				if (e.linear && e.type !== b) {
					let a = Math.max(e.r * 2, e.bx1 - e.bx0 + e.r * 2);
					c.roundRect(r - a / 2, i - e.r, a, e.r * 2, e.r).fill({
						color: E(t, O(e, n), n ? 62 : 42),
						alpha: e.a * .85
					});
				} else if (e.type === b) {
					let t = E(0, O(e, n), n ? 60 : 40);
					n && c.circle(r, i, e.r + 6).fill({
						color: E(0, 90, 55),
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
				} else if (S(e.type)) {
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
					color: E(t, 90, 64),
					alpha: .12
				}), c.circle(r, i, e.r).fill({
					color: E(t, O(e, n), n ? e.type === b ? 86 : 62 : 42),
					alpha: e.a
				});
				(e === this.selected || e === this.hover) && c.circle(r, i, e.r + 2.5).stroke({
					width: 1.5,
					color: 16777215,
					alpha: .9
				});
			}
		}
		if (this.ghosts.length) {
			// A merged name glides into the node that absorbed it and fades as it lands; a removed point fades in place.
			let e = performance.now();
			this.ghosts = this.ghosts.filter((t) => {
				let n = Math.min(1, (e - t.t0) / (t.to ? 420 : 260)), r = n < .5 ? 4 * n ** 3 : 1 - (-2 * n + 2) ** 3 / 2, i = t.to ?? t;
				if (n >= 1 || t.to && (this.nodes.get(i.id) !== i || !Number.isFinite(i.x))) return !1;
				return t.to && c.circle(i.x, i.y, i.r + 5 + 7 * r).fill({
					color: E(t.hue, 82, 70),
					alpha: .1 * Math.sin(Math.PI * n)
				}).circle(i.x, i.y, i.r + 2 + 4 * r).fill({
					color: E(t.hue, 82, 70),
					alpha: .16 * Math.sin(Math.PI * n)
				}), c.circle(t.x + (i.x - t.x) * r, t.y + (i.y - t.y) * r, Math.max(1.5, t.r * (1 - .4 * r))).fill({
					color: E(t.hue, 82, 62),
					alpha: t.a * (1 - n * n)
				}), !0;
			});
		}
		this.drawLabels(i, a, o);
	}
	drawLabels(e, t, n) {
		let r = this.world.scale.x, a = [];
		if (this.anchored) for (let e of this.tps) e && e.act && a.push({
			n: e,
			s: String(e.timeIndex + 1),
			pinned: !0
		});
		let o = /* @__PURE__ */ new Set();
		// MW patch: a node's name is its own title, shown on the node when selected or hovered.
		// MW patch (navigator, 2026-10-28, Nik): every visible node shows its name at all times.
		for (let q of this.sim.nodes()) q.act && q.a > .15 && q.type !== b && !S(q.type) && o.add(q);
		t && !S(t.type) && o.add(t);
		this.hover && this.hover.type !== b && !S(this.hover.type) && o.add(this.hover);
		for (let e of o) a.push({
			n: e,
			s: e.label.length > 30 ? e.label.slice(0, 29) + "…" : e.label,
			pinned: !1
		});
		for (; this.labelPool.length < a.length;) {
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
		let s = a.map((e, t) => {
			let n = this.labelPool[t];
			n.text !== e.s && (n.text = e.s), n.scale.set(1 / r);
			let i = this.labOff.get(e.n.id) ?? {
				ox: 0,
				oy: 0
			};
			this.labOff.set(e.n.id, i);
			let a = e.n.x, o = e.pinned ? e.n.y + 20 / r : e.n.y - (this.frameImages.get(e.n.id)?.texture ? this.frameSize(e.n).h / 2 : e.n.r) - 9 / r;
			return {
				...e,
				t: n,
				o: i,
				ax: a,
				ay: o,
				w: n.width + 10 / r,
				h: n.height + 4 / r
			};
		}), c = new Set(s.filter((e) => !e.pinned).map((e) => e.n)), l = !1;
		for (let t of e) {
			if (S(t.type)) {
				let e = this.bb(t);
				t.lw !== e.w / 2 && (t.lw = e.w / 2, t.lh = 0, l = !0);
				continue;
			}
			let e = c.has(t) ? s.find((e) => e.n === t) : null, n = e ? e.w / 2 : 0, r = e ? e.h + 9 : 0;
			(Math.abs((t.lw ?? 0) - n) > 4 || Math.abs((t.lh ?? 0) - r) > 4) && (t.lw = n, t.lh = r, l = !0);
		}
		if (l && (this.selected || !this.hover) && (this.refreshCollide(), this.reheat(.12)), t) {
			for (let e of s) if (!e.pinned && e.n !== t && !(this.keepLayout && this.stableIds.has(e.n.id)) && Math.hypot(e.o.ox, e.o.oy) < 1 / r) {
				let n = e.ax - t.x, i = e.ay - t.y, a = Math.hypot(n, i) || 1;
				e.o.ox = n / a * 24 / r, e.o.oy = i / a * 24 / r;
			}
		}
		let u = (t ? 8 : 4) / r, d = 0;
		for (let e = 0; e < d; e++) for (let e = 0; e < s.length; e++) for (let n = e + 1; n < s.length; n++) {
			let r = s[e], i = s[n], a = i.ax + i.o.ox - (r.ax + r.o.ox), o = i.ay + i.o.oy - (r.ay + r.o.oy), c = (r.w + i.w) / 2 + u - Math.abs(a), l = (r.h + i.h) / 2 + u - Math.abs(o);
			if (c <= 0 || l <= 0) continue;
			let d = r.pinned || r.n === t || this.keepLayout && this.stableIds.has(r.n.id) ? 0 : 1, f = i.pinned || i.n === t || this.keepLayout && this.stableIds.has(i.n.id) ? 0 : 1;
			if (!d && !f) continue;
			let p = .9 / (d + f);
			if (l < c * 1.6) {
				let e = (o >= 0 ? 1 : -1) * l * p;
				r.o.oy -= e * d, i.o.oy += e * f;
			} else {
				let e = (a >= 0 ? 1 : -1) * c * p;
				r.o.ox -= e * d, i.o.ox += e * f;
			}
		}
		let f = t ? .995 : .82, p = 420 / r, m = this.leaderG.clear();
		this.labelPool.forEach((e, i) => {
			let a = s[i];
			if (e.visible = !!a, !a) return;
			let o = this.keepLayout && this.stableIds.has(a.n.id) ? 1 : f;
			a.o.ox = 0, a.o.oy = 0;
			let c = Math.max(12 + a.w / 2, Math.min(this.W - 12 - a.w / 2, a.ax + a.o.ox)), l = Math.max(12 + a.h / 2, Math.min(this.H - 12 - a.h / 2, a.ay + a.o.oy));
			a.o.ox = c - a.ax, a.o.oy = l - a.ay;
			let u = c, d = l, h = t && a.n !== t && !n.has(a.n.id);
			e.position.set(u, d), e.alpha = h ? .25 : a.pinned ? .8 : 1, a.pinned || (m.roundRect(u - a.w / 2, d - a.h / 2, a.w, a.h, 4 / r).fill({
				color: 725024,
				alpha: .78
			}));
		});
		// MW patch (viewer-latency): each speech bubble keeps its own text object, so a bubble appearing or leaving
		// never re-rasterises the text of every other bubble.
		let h = this._bubbleText ??= /* @__PURE__ */ new Map(), g = new Set(e.filter((e) => S(e.type) && e.a > .15)), _f = this._bubbleFree ??= [];
		for (let [e, t] of h) g.has(e) && this.nodes.get(e.id) === e || (t.visible = !1, h.delete(e), _f.push(t));
		for (let e of g) {
			let r = h.get(e);
			if (!r) {
				r = _f.pop() ?? new i({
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
				}), r.parent || (r.anchor.set(.5, .5), this.labels.addChild(r)), h.set(e, r);
			}
			if (r.visible = !0, e === t) {
				r.visible = !1;
				continue;
			}
			let a = this.bb(e);
			a.dot ? r.visible = !1 : (r.text !== a.L && (r.text = a.L), r.style.wordWrapWidth !== a.w - 10 && (r.style.wordWrapWidth = a.w - 10), r.style.fontSize !== a.fs && (r.style.fontSize = a.fs, r.style.lineHeight = a.lh), r.position.set(e.x, e.y), r.alpha = e.a * (t && e !== t && !n.has(e.id) ? .35 : 1));
		}
		let _ = this.topText;
		if (_.visible = !1, t && S(t.type)) {
			let e = this.bb(t);
			e.dot || (_.visible = !0, _.text !== e.L && (_.text = e.L), _.style.wordWrapWidth = e.w - 10, _.style.fontSize = e.fs, _.style.lineHeight = e.lh, _.position.set(t.x, t.y), _.alpha = 1);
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
			if (r.type === b && !this.anchored) continue;
			let i = Math.hypot(r.x - e.x, r.y - e.y);
			if (this.frameImages.get(r.id)?.container.visible) {
				let { w: t, h: n } = this.frameSize(r);
				Math.abs(r.x - e.x) <= t / 2 + 3 && Math.abs(r.y - e.y) <= n / 2 + 3 && (i = 0);
			}
			if (r.linear && r.type !== b && Math.abs(r.y - e.y) < r.r + 4 && e.x >= r.bx0 - r.r && e.x <= r.bx1 + r.r && (i = 0), S(r.type)) {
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
		}), this.el.bar.addEventListener("pointermove", (e) => {
			r && this.setWindow(n(e));
		});
		let i = () => {
			r = this.timelineDragActive = !1, this.keepLayout || (this.userLayoutChange(), this.reheat(.18));
		};
		// MW patch (viewer-latency): the window strip is draggable. Its body moves the window along the timeline, an
		// edge resizes it while the other edge stays put. Moves are in whole time points from where the drag started.
		let winDrag = null;
		this.el.win.addEventListener("pointerdown", (e) => {
			e.stopPropagation(), e.preventDefault();
			let [t, r] = this.windowRange();
			winDrag = {
				mode: e.target.dataset?.winEdge ?? "move",
				p: n(e),
				lo: t,
				hi: r,
				center: this.center
			}, this.timelineDragActive = !0, this.el.win.setPointerCapture(e.pointerId);
		}), this.el.win.addEventListener("pointermove", (e) => {
			if (!winDrag) return;
			let t = Math.round(n(e) - winDrag.p), r = Math.max(0, this.tps.length - 1);
			if (winDrag.mode === "move") return this.setWindow(winDrag.center + t);
			let o = winDrag.mode === "l" ? Math.max(0, Math.min(winDrag.hi, winDrag.lo + t)) : winDrag.lo, s = winDrag.mode === "r" ? Math.max(winDrag.lo, Math.min(r, winDrag.hi + t)) : winDrag.hi, c = s - o + 1;
			this.setWindow(o + Math.floor((c - 1) / 2), c);
		});
		let winUp = () => {
			winDrag && (winDrag = null, i());
		};
		this.el.win.addEventListener("pointerup", winUp), this.el.win.addEventListener("pointercancel", winUp);
		this.el.bar.addEventListener("pointerup", i), this.el.bar.addEventListener("pointercancel", i), this.el.bar.addEventListener("wheel", (e) => {
			e.preventDefault(), this.glide(e);
		}, { passive: !1 }), this.el.toggle.addEventListener("click", () => this.setPanelOpen(!this.panelOpen)), this.el.span.addEventListener("input", () => this.setWindow(this.center, Number(this.el.span.value))), this.el.vis.addEventListener("scroll", () => this.opts.onViewChange?.(), !0), this.el.detail.addEventListener("scroll", () => this.opts.onViewChange?.(), !0), window.addEventListener("keydown", (e) => {
			// MW patch (viewer-latency): arrows are split. Up/Down move only the IN VIEW bar, Left/Right only the
			// timeline knob. The IN VIEW slider keeps focus after a drag, so its native arrows (Left/Right = zoom)
			// are taken over here; other inputs, text areas and editable text keep their arrows.
			let t = e.target, n = t === this.el.span;
			if (!n && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
			if (e.key === "Escape") return this.select(null);
			let r = {
				ArrowRight: [1, 0],
				ArrowLeft: [-1, 0],
				ArrowUp: [0, 1],
				ArrowDown: [0, -1]
			}[e.key];
			r && (n && e.preventDefault(), this.setWindow(this.center + r[0], this.span + r[1]));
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
		}), this.el.detail.addEventListener("click", (e) => {
			let t = e.target.closest("[data-node]");
			if (!t) return;
			let n = this.nodes.get(t.dataset.node);
			n?.type === b && this.setWindow(n.timeIndex), this.select(n ?? null);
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
		let [e] = this.windowRange(), t = this.selected?.type === b && this.inWindow(this.selected.timeIndex) ? this.selected : this.tps[this.center] ?? this.tps[e];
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
		let [e, t] = this.windowRange(), n = [...this.nodes.values()].filter((e) => e.type !== b && this.inScope(e) && this.visible(e)), r = {};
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
		return [...this.nodes.values()].filter((t) => t.type !== b && (!e || this.inScope(t))).map((e) => ({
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
			// MW patch (viewer-latency): the strip reaches 6 px past each end of the window (the inner line is the exact range).
			left: `${i(a) - 6}px`,
			width: `${Math.max(12, i(o) - i(a)) + 12}px`
		};
		e ? this.barMotion = [d(this.el.win, c, s)] : Object.assign(this.el.win.style, c);
		let u = this.stats();
		this.el.hud.style.display = "none", `${u.nodes}${u.edges}${a + 1}${o + 1}${t}`;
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
		for (let t of this.nodes.values()) if (t.type !== b && t.act > 0) {
			let n = t.level;
			(e[n] ??= {})[t.type] = (e[n][t.type] ?? 0) + 1;
		}
		for (let t of this.nodes.values()) if (t.type !== b) {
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
	renderDetail() {
		this.pendingDetailScroll?.node !== this.selected && this.clearDetailScrollRestore(), this.updatePanelMode();
		let e = this.selected;
		if (!e) {
			this.replacePanel(this.el.detail, "", !1), this.detailNode = void 0;
			return;
		}
		let t = [...this.scopedNeighbours(e)].map((e) => this.nodes.get(e)), n = {};
		for (let e of t) (n[e.type] ??= []).push(e);
		let r = (n[b] ?? []).sort((e, t) => e.timeIndex - t.timeIndex);
		delete n[b];
		let i = D(e), a = Object.entries(e.props ?? {}).filter(([k, e]) => e != null && !hiddenProp(k, e)), o = (e) => Array.isArray(e) ? e.map(o).join(" · ") : typeof e == "object" ? JSON.stringify(e, null, 2) : String(e), s = `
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
      <div class="text-[10px] font-bold uppercase tracking-[.18em]" style="color:hsl(${i} 80% 72%)">${e.type === b ? "Time point " + (e.timeIndex + 1) : y(e.level + " · " + g(e.type))}</div>
      <div class="mt-1 text-[15px] font-semibold leading-snug">${y(e.label)}</div>
      <div class="mt-1 text-ink-300">${t.length} connections${e.type === b ? "" : ` · in ${r.length} time point${r.length === 1 ? "" : "s"}`}</div>
      ${a.length ? `<div class="mt-3 space-y-1">${a.map(([e, t]) => `<div class="flex gap-2 border-b border-ink-700 pb-1"><span class="min-w-16 text-ink-500">${y(e)}</span><span class="min-w-0 flex-1 whitespace-pre-wrap break-words">${y(o(t))}</span></div>`).join("")}</div>` : ""}
      ${castLooksHtml(e.props?.identities, e.media, (id) => this.nodes.get(id)?.timeIndex == null ? null : this.nodes.get(id).timeIndex + 1)}
      ${r.length ? `<div class="mt-4 mb-1 text-[10px] uppercase tracking-[.18em] text-ink-300">Time points</div><div class="flex flex-wrap gap-1">${r.map((e) => `<button data-node="${e.id}" class="min-w-7 rounded-full border px-2 py-0.5 tabular-nums transition-colors ${this.inWindow(e.timeIndex) ? "border-ink-100 bg-ink-100 text-ink-900" : "border-ink-700 text-ink-300 hover:border-ink-300"}">${e.timeIndex + 1}</button>`).join("")}</div>` : ""}
      ${Object.entries(n).map(([e, t]) => `<div class="mt-4 mb-1 flex items-center gap-2 text-[10px] uppercase tracking-[.18em] text-ink-300"><span class="size-2 rounded-full" style="background:hsl(${v(e)} 80% 62%)"></span>${y(g(e))} · ${t.length}</div>
        ${t.slice(0, 40).map((e) => `<button data-node="${e.id}" class="block w-full truncate rounded px-2 py-0.5 text-left hover:bg-ink-800">${y(e.label)}</button>`).join("")}${t.length > 40 ? `<div class="px-2 text-ink-500">+${t.length - 40} more</div>` : ""}`).join("")}`, c = this.replacePanel(this.el.detail, s, this.detailNode === e.id);
		if (this.detailNode = e.id, c) {
			let e = this.el.detail.querySelector("[data-preview]");
			e?.addEventListener("error", () => e.remove(), { once: !0 });
		}
	}
};
//#endregion
// MW patch (cast looks, 2026-10-24): the Looks section of a cast node, built from props.identities (Story Atom castIdentities).
// Plain words only: names, ages, differences, time point numbers and the identity sheet/icon thumbnails. No ids.
function castLooksHtml(identities, media = [], tpNumber = () => null) {
	if (!Array.isArray(identities) || !identities.length) return "";
	let thumb = (mediaId, label) => {
		let m = mediaId && media.find((x) => x.media_id === mediaId && x.thumbnail_url);
		return m ? `<figure class="min-w-0 rounded-lg border border-ink-700 bg-ink-900/60 p-1"><img src="${y(m.thumbnail_url)}" alt="${y(label)}" loading="lazy" class="h-20 w-full rounded-md object-contain"><figcaption class="mt-1 truncate px-1 text-[10px] text-ink-300">${y(label)}</figcaption></figure>` : "";
	};
	let rows = identities.map((idn) => {
		let states = Array.isArray(idn.states) ? idn.states : [];
		let age = idn.age == null || idn.age === "" ? "" : ` <span class="text-ink-400">· age ${y(idn.age)}</span>`;
		let base = idn.is_base ? ' <span class="rounded bg-ink-800 px-1 text-[9px] uppercase tracking-wider text-ink-300">base</span>' : "";
		let lines = states.length ? states.map((s) => {
			let pts = (Array.isArray(s.time_points) ? s.time_points : []).map(tpNumber).filter((n) => n != null).sort((a, b) => a - b);
			return `<div class="flex gap-2 pl-2 text-[11px]"><span class="min-w-0 flex-1 break-words">${y(s.differences || "Look")}</span><span class="shrink-0 tabular-nums text-ink-400">${pts.length ? "time point " + pts.join(", ") : "no time point"}</span><span class="shrink-0 ${s.confirmed ? "text-focus" : "text-ink-500"}">${s.confirmed ? "confirmed" : "suggested"}</span></div>`;
		}).join("") : '<div class="pl-2 text-[11px] text-ink-500">No looks yet</div>';
		let pics = thumb(idn.sheet_media_id, "Sheet") + thumb(idn.icon_media_id, "Icon");
		return `<div class="rounded-lg bg-ink-900 p-2"><div class="font-medium">${y(idn.name || "Unnamed")}${base}${age}</div>${pics ? `<div class="mt-2 grid grid-cols-2 gap-2">${pics}</div>` : ""}<div class="mt-2 space-y-1">${lines}</div></div>`;
	}).join("");
	return `<section class="mt-4 mb-4" aria-label="Looks"><div class="mb-2 text-[10px] font-bold uppercase tracking-[.18em] text-ink-300">Looks · ${identities.length}</div><div class="space-y-2">${rows}</div></section>`;
}
// MW patch (cast looks, 2026-10-24): the generic props list never prints identities, board media or ids.
function hiddenProp(key, value) {
	return key === "identities" || /(^|_)(media|ids?)($|_)/i.test(key) || JSON.stringify(value ?? null).includes("media_id");
}
export { k as GraphNavigator, f as LEVELS, m as LEVEL_HUE, p as LEVEL_NAMES, _ as TYPE_HUE, y as esc, h as levelOf, v as typeHue, g as typeName, castLooksHtml, hiddenProp };

// MW patch (navigator, 2026-10-28, Nik): node size follows the free space around each node.
// Characters up to a 512 px circle (r 256), locations up to 512 on the long side, time points with media up to 1K;
// never below the old size; shrinks when neighbours compete (collision keeps comfortable spacing).
const MW_MAX = { cast: 256, place: 160, tp: 512, other: 90 };
const mwIsCast = (t) => /(^|\.)(cast|character)$/i.test(t || "");
const mwIsPlace = (t) => /(^|\.)(location|place|setting)$/i.test(t || "");
function mwGap(nav) {
  const now = Math.floor(performance.now() / 250);
  if (nav._mwGapT === now && nav._mwGap) return nav._mwGap;
  nav._mwGapT = now; nav._mwGap = nav._mwGap || new Map();
  try {
    const all = nav.sim && typeof nav.sim.nodes === "function" ? nav.sim.nodes() : [];
    const act = all.filter((q) => q.act && Number.isFinite(q.x) && (mwIsCast(q.type) || mwIsPlace(q.type) || q.type === "TIME_POINT"));
    const pts = all.filter((q) => q.act && Number.isFinite(q.x)), gap = new Map();
    if (pts.length > 4000) return nav._mwGap;
    for (const a of act) {
      let d = Infinity;
      for (const o of pts) if (o !== a) { const h = Math.hypot(o.x - a.x, o.y - a.y) - (o._mwR ?? o.r ?? 4); if (h < d) d = h; }
      gap.set(a.id, d);
    }
    nav._mwGap = gap;
  } catch (err) { console.warn("mwGap", err); }
  return nav._mwGap;
}function mwFit(e, nav, min, max) {
  // MW patch (navigator, 2026-10-28, Nik): cast wins the space; locations shrink to make room.
  const share = mwIsCast(e.type) ? 0.6 : mwIsPlace(e.type) ? 0.22 : 0.45;
  const g = mwGap(nav).get(e.id); const room = Number.isFinite(g) ? g * share : max;
  const prev = e._mwR ?? min, want = Math.max(min, Math.min(max, room));
  const r = prev + (want - prev) * 0.08; e._mwR = r; return r;
}
function mwR(e, nav) {
  if (!e.act) return 2.6;
  const base = Math.min(30, 3 + 2.6 * Math.sqrt(e.sdeg ?? 0));
  const w = Math.min(1, 0.35 + Math.sqrt(e.sdeg ?? 0) / 6);
  if (!mwIsCast(e.type) && !mwIsPlace(e.type)) return base;
  const max = mwIsCast(e.type) ? MW_MAX.cast : MW_MAX.place * w;
  return mwFit(e, nav, base, Math.max(base, max));
}
function mwTpR(e, nav) {
  if (!e.act) return 4;
  const media = nav.frameImages && nav.frameImages.has && nav.frameImages.has(e.id);
  return media ? mwFit(e, nav, 7, MW_MAX.tp) : 7;
}// MW patch (navigator, 2026-10-28, Nik): frames. Cast = circle up to 512; locations = native aspect, long side up to 512;
// time points with media = native aspect, long side up to 1024. Everything else keeps its old frame.
function mwFrame(e, nav) {
  const r0 = e.thumbnail_ratio, ratio = typeof r0 == "number" && Number.isFinite(r0) && r0 > 0 ? Math.max(.44, Math.min(2.5, r0)) : 16 / 9;
  const side = (L) => ratio >= 1 ? { w: L, h: L / ratio } : { w: L * ratio, h: L };
  if (mwIsCast(e.type)) { const d = Math.max(34, Math.min(512, (e.r || 17) * 2)); return { w: d, h: d }; }
  if (mwIsPlace(e.type)) return side(Math.max(34, Math.min(512, (e.r || 17) * 2)));
  if (e.type === "TIME_POINT" && (e._mwR ?? 0) > 12) return side(Math.max(54, Math.min(1024, e._mwR * 2)));
  return null;
}