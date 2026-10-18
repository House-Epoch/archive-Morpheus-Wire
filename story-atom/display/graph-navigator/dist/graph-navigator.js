import { Application as e, Container as t, Graphics as n, Text as r } from "pixi.js";
import { forceCollide as i, forceLink as a, forceManyBody as o, forceSimulation as s, forceY as c } from "d3-force";
import { animate as l } from "motion";
//#region src/types.ts
var u = [
	"L6",
	"L5",
	"L4",
	"L3",
	"L2",
	"L1"
], d = {
	L1: "Root atoms",
	L2: "Story foundations",
	L3: "World & events",
	L4: "Entities",
	L5: "Structure",
	L6: "Expression",
	U: "Unassigned"
}, f = {
	L1: 268,
	L2: 228,
	L3: 168,
	L4: 38,
	L5: 330,
	L6: 196,
	U: 220
}, p = (e) => {
	let t = e.match(/^L([1-6])(?![0-9])/);
	return t ? "L" + t[1] : "U";
}, m = (e) => e.replace(/^L[1-6]\./, "").replace(/_/g, " ").toLowerCase(), h = {
	CAST: 135,
	LOCATION: 275,
	PROP: 320,
	TIME_OF_DAY: 48,
	DIALOGUE: 210,
	BEAT: 175
}, g = (e) => {
	let t = e.replace(/^L[1-6]\./, "");
	if (h[t] !== void 0) return h[t];
	let n = 0;
	for (let e of t) n = (n * 31 + e.charCodeAt(0)) % 997;
	return 30 + n * 137.5 % 300;
}, _ = (e) => String(e ?? "").replace(/[&<>"]/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;"
})[e]), v = "TIME_POINT", y = (e) => /(^|\.)BEAT$/.test(e), b = (e) => /(^|\.)dialogue$/i.test(e), x = (e) => /(^|\.)(cast|character)$/i.test(e), S = 28, C = (e, t = S, n = 5.6, r = 13, i = 3) => {
	let a = e.length > t * i ? e.slice(0, t * i - 1) + "…" : e, o = Math.min(i, Math.max(1, Math.ceil(a.length / t)));
	return {
		L: a,
		w: Math.min(a.length, t) * n + 16,
		h: o * r + 10
	};
}, w = (e, t, n) => {
	t /= 100, n /= 100;
	let r = (t) => (t + e / 30) % 12, i = t * Math.min(n, 1 - n), a = (e) => n - i * Math.max(-1, Math.min(r(e) - 3, Math.min(9 - r(e), 1)));
	return Math.round(a(0) * 255) << 16 | Math.round(a(8) * 255) << 8 | Math.round(a(4) * 255);
}, T = (e) => e.type === v ? 0 : g(e.type), E = (e, t) => e.type === v ? t ? 85 : 35 : t ? 82 : 20, D = class {
	root;
	opts;
	app = new e();
	world = new t();
	edgeG = new n();
	nodeG = new n();
	leaderG = new n();
	labels = new t();
	topG = new n();
	topText = new r({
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
	ready;
	constructor(e, t = {}) {
		this.root = e, this.opts = t, e.classList.add("sa-graph-navigator"), e.innerHTML = "\n    <div class=\"grid h-full grid-cols-[1fr_300px] bg-ink-900 text-[12px] text-ink-100\">\n      <div class=\"relative grid min-h-0 grid-cols-[52px_1fr] grid-rows-[1fr_60px]\">\n        <div class=\"flex flex-col items-center gap-2 border-r border-ink-700 bg-ink-950/60 py-3\">\n          <span class=\"text-[9px] font-semibold tracking-[.2em] text-ink-500 [writing-mode:vertical-rl] rotate-180\">IN VIEW</span>\n          <input data-span type=\"range\" min=\"1\" max=\"20\" value=\"6\" class=\"gn-vrange flex-1\">\n          <span data-spanval class=\"text-sm font-bold tabular-nums text-focus\">6</span>\n        </div>\n        <div data-stage class=\"relative min-h-0 overflow-hidden bg-[radial-gradient(ellipse_at_50%_35%,#141c38_0%,#0b1020_65%)]\">\n          <div data-hud class=\"pointer-events-none absolute left-4 top-3 z-10 text-[11px] text-ink-300\"></div>\n        </div>\n        <div class=\"border-t border-r border-ink-700 bg-ink-950/60\"></div>\n        <div data-bar class=\"relative cursor-pointer select-none border-t border-ink-700 bg-ink-950/60\">\n          <div data-track class=\"absolute inset-x-8 top-1/2 h-[3px] -translate-y-1/2 rounded-full bg-ink-700\"></div>\n          <div data-win class=\"pointer-events-none absolute top-1/2 h-[3px] -translate-y-1/2 rounded-full bg-focus/70\"></div>\n          <div data-thumb style=\"width:22px;height:22px;background:var(--color-ink-900);border:2px solid var(--color-focus);box-shadow:0 0 14px rgba(92,200,255,.55)\" class=\"absolute top-1/2 -translate-x-1/2 -translate-y-1/2 cursor-grab rounded-full border-2 bg-ink-900 transition-transform hover:scale-110 active:scale-95\"></div>\n        </div>\n      </div>\n      <aside class=\"grid min-h-0 grid-rows-[auto_1fr] border-l border-ink-700 bg-ink-850\">\n        <section data-vis class=\"max-h-[55vh] overflow-auto border-b border-ink-700 p-3\"></section>\n        <section data-detail class=\"min-h-0 overflow-auto p-4\"></section>\n      </aside>\n    </div>";
		let n = (t) => e.querySelector(`[data-${t}]`);
		this.el = {
			stage: n("stage"),
			vis: n("vis"),
			detail: n("detail"),
			bar: n("bar"),
			track: n("track"),
			win: n("win"),
			thumb: n("thumb"),
			span: n("span"),
			spanVal: n("spanval"),
			hud: n("hud")
		}, this.ready = this.init();
	}
	async init() {
		await this.app.init({
			resizeTo: this.el.stage,
			antialias: !0,
			backgroundAlpha: 0,
			resolution: window.devicePixelRatio || 1,
			autoDensity: !0
		}), this.el.stage.appendChild(this.app.canvas), this.world.addChild(this.edgeG, this.nodeG, this.leaderG, this.labels, this.topG, this.topText), this.topText.anchor.set(.5, .5), this.app.stage.addChild(this.world), this.sim = s([]).alphaDecay(.035).velocityDecay(.6).alphaMin(.002).force("link", a([]).id((e) => e.id).distance((e) => e.tp ? 0 : 56).strength((e) => e.tp ? 0 : .35)).force("charge", o().strength(-46).distanceMax(240).theta(.9)).force("collide", i((e) => this.collideR(e)).iterations(2)).force("level", c((e) => this.levelY(e)).strength((e) => this.anchored ? b(e.type) ? .3 : /prop/i.test(e.type) ? .5 : .28 : 0)).force("time", (e) => this.timeForce(e)).force("gimbal", () => this.gimbal()), this.measure(), new ResizeObserver(() => {
			this.measure(), this.placeLinear(!0), this.renderBar(), this.reheat(.2);
		}).observe(this.el.stage), this.app.ticker.add(() => this.frame()), this.bindInput();
	}
	measure() {
		let e = this.el.stage.getBoundingClientRect();
		this.W = e.width || 800, this.H = e.height || 600;
	}
	get tpY() {
		return this.H - 34;
	}
	get beatY() {
		return this.H - 70;
	}
	async load(e) {
		await this.ready, this.nodes.clear(), this.links = [], this.adj.clear(), this.tps = [], this.labOff.clear(), this.selected = this.hover = null, this.world.position.set(0, 0), this.world.scale.set(1), e.timepoints.forEach((e) => this.addTimepoint(e, !0)), e.nodes.forEach((e) => this.addNode(e, !0)), e.edges.forEach((e) => this.addEdge(e, !0)), this.center = Math.min(Math.floor((this.span - 1) / 2), Math.max(0, this.tps.length - 1)), this.commit(1), this.placeLinear(!0), this.sim.stop();
		for (let e = 0; e < 220; e++) this.sim.tick();
		this.sim.alpha(.05).restart();
	}
	async sync(e) {
		if (await this.ready, !this.tps.length || !e.timepoints.length || this.tps[0]?.id !== e.timepoints[0].id) return this.load(e);
		let t = [...this.nodes.values()], n = this.tps.length;
		for (let t of e.timepoints) this.nodes.has(t.id) || this.addTimepoint(t, !0);
		let r = [];
		for (let t of e.nodes) {
			let e = this.nodes.get(t.id);
			e ? Object.assign(e, t) : (this.addNode(t, !0), r.push(this.nodes.get(t.id)));
		}
		let i = this.links.length;
		for (let t of e.edges) this.addEdge(t, !0);
		if (!r.length && this.links.length === i && this.tps.length === n) {
			this.renderDetail();
			return;
		}
		let a = [];
		for (let e of t) !e.linear && e.fx == null && (e.fx = e.x, e.fy = e.y, a.push(e));
		for (let e of r) e.a = 0;
		this.commit(0), this.sim.alpha(.3);
		for (let e = 0; e < 80; e++) this.sim.tick();
		for (let e of a) e.fx = null, e.fy = null, e.vx = 0, e.vy = 0;
		this.sim.alpha(.02).restart();
	}
	addTimepoint(e, t = !1) {
		let n = {
			id: e.id,
			type: v,
			label: e.label,
			level: "T",
			index: e.index,
			act: 0,
			deg: 0,
			r: 0,
			a: 0,
			linear: !0,
			props: {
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
			level: p(e.type),
			act: 0,
			deg: 0,
			r: 0,
			a: 0,
			x: this.W / 2,
			y: this.H / 2,
			linear: y(e.type)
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
			tp: n.type === v || r.type === v
		}), this.adj.get(n.id).add(r.id), this.adj.get(r.id).add(n.id), n.deg++, r.deg++;
		let i = n.type === v ? n : r.type === v ? r : null, a = i === n ? r : n;
		i && !a.linear && a.deg === 1 && (a.x = (i.tx ?? 0) + (Math.random() - .5) * 40, a.y = this.levelY(a) + (Math.random() - .5) * 20), t || this.commit(.25);
	}
	commit(e) {
		this.computeActivity();
		let t = [...this.nodes.values()].filter((e) => this.visible(e) && this.inScope(e)), n = new Set(t);
		for (let e of t) if (!e.linear && e.r < .5) {
			let t = 0, n = 0;
			for (let r of this.adj.get(e.id)) {
				let e = this.nodes.get(r);
				e.type === v && this.inWindow(e.index) && (t += e.tx, n++);
			}
			n && (e.x = t / n + (Math.random() - .5) * 30, e.y = this.levelY(e) + (Math.random() - .5) * 20, e.vx = e.vy = 0);
		}
		for (let e of this.nodes.values()) n.has(e) || (e.r = 0, e.a = 0, this.labOff.delete(e.id));
		this.sim.nodes(t);
		let r = t.filter((e) => !e.linear).length || 1, i = this.W * (this.tpY - 60);
		this.sim.force("charge").strength(-Math.max(30, Math.min(600, i / r / 9)) * (this.anchored ? 1 : .4)).distanceMax(Math.max(this.W, this.H)), this.sim.force("link").distance((e) => e.tp ? 0 : Math.max(40, Math.min(160, Math.sqrt(i / r) * .9))), this.sim.force("link").links(this.links.filter((e) => n.has(e.source) && n.has(e.target))), this.el.span.max = String(Math.max(1, this.tps.length)), this.computeActivity(), this.placeLinear(), this.renderBar(), this.renderVis(), this.renderDetail(), this.reheat(e);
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
			if (e.linear || e.type === v || e.fx != null) continue;
			if (this.anchored && e.tx != null) {
				let t = Math.max(30, Math.min(this.W - 30, e.tx));
				e.x += (t - e.x) * (.05 + Math.min(.2, this.scrollV * .05));
			}
			e.vx *= .9, e.vy *= .85, Math.abs(e.vx) < .05 && (e.vx = 0), Math.abs(e.vy) < .08 && (e.vy = 0);
			let t = b(e.type) ? 1.5 : 1;
			e.vy = Math.max(-1.6 * t, Math.min(1.6 * t, e.vy)), e.vx = Math.max(-n * t, Math.min(n * t, e.vx));
		}
		let r = this.sim.nodes().filter((e) => b(e.type) && e.a > .15);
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
			e?.type === v && (t < 0 || e.index < t) && (t = e.index);
		}
		return t;
	}
	bb(e) {
		let t = C(e.label);
		if (!this.anchored) return {
			...t,
			dot: !1,
			fs: 10,
			lh: 13
		};
		let n = C(e.label, 18, 5, 12, 4), r = e;
		if (r._tk !== this._tk && !(r._lock > this._tk)) {
			r._tk = this._tk;
			let i = r._rx ?? e.x, a = r._lane ?? 0, o = Math.min(i - 4, this.W - 4 - i) * 2 + 40;
			for (let t of this.sim.nodes()) {
				let n = t;
				if (t === e || !b(t.type) || (n._lane ?? 0) !== a) continue;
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
		return b(e.type) ? this.bb(e).h / 2 + 4 : e.linear ? 0 : Math.max(e.r + 3, (e.lw ?? 0) * .6, (e.lh ?? 0) + e.r);
	}
	refreshCollide() {
		this.sim.force("collide").radius((e) => this.collideR(e));
	}
	reheat(e) {
		this.sim && this.sim.alpha() < e && this.sim.alpha(e).restart();
	}
	levelY(e) {
		if (e.type === v) return this.tpY;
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
		for (let t of this.tps) t && (t.tx = this.tpTargetX(t.index), t.fy = this.tpY, e && (t.fx = t.tx, t.x = t.tx, t.y = t.fy));
	}
	beatSpan(e) {
		let t = Infinity, n = -Infinity;
		for (let r of this.adj.get(e.id)) {
			let e = this.nodes.get(r);
			e.type === v && (t = Math.min(t, e.fx), n = Math.max(n, e.fx));
		}
		return t === Infinity ? [this.W / 2, this.W / 2] : [t, n];
	}
	timeForce(e) {
		let t = new Set(this.sim.nodes()), n = this._mouse;
		if (n) for (let e of t) {
			if (e.linear || e.type === v) continue;
			let t = n.x - e.x, r = n.y - e.y, i = Math.hypot(t, r);
			if (i > 120 || i < 2) continue;
			let a = 1 - i / 120, o = (Math.exp(1.8 * a) - 1) / (Math.E ** 1.8 - 1) * (e === this.hover ? 1 : .28);
			e.vx += t * o * .3, e.vy += r * o * .3;
		}
		let r = [];
		for (let e of t) {
			if (!b(e.type) || !this.anchored) continue;
			let n = null;
			for (let r of this.adj.get(e.id)) {
				let e = this.nodes.get(r);
				e.type === v && this.inWindow(e.index) ? n = e : x(e.type) && t.has(e);
			}
			n && r.push({
				n: e,
				tp: n
			});
		}
		r.sort((e, t) => e.tp.index - t.tp.index || (e.n.index ?? 0) - (t.n.index ?? 0));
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
			if (t.linear || b(t.type)) continue;
			let n = 0, r = 0;
			for (let e of this.adj.get(t.id)) {
				let t = this.nodes.get(e);
				if (t.type !== v) continue;
				let i = +!!this.inWindow(t.index);
				n += (t.fx ?? 0) * i, r += i;
			}
			let i = r ? n / r : this.W / 2, a = this.anchored ? r ? .3 : .08 : .02;
			if (/action/i.test(t.type) && this.anchored) {
				let e = null;
				for (let n of this.adj.get(t.id)) {
					let t = this.nodes.get(n);
					t.type === v && this.inWindow(t.index) && (!e || t.index < e.index) && (e = t);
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
		let e = this.tps.length, t = Math.min(this.span, Math.max(e, 1)), n = Math.max(0, Math.min(Math.max(0, e - t), this.center - Math.floor((t - 1) / 2)));
		return [n, Math.min(e - 1, n + t - 1)];
	}
	inWindow(e) {
		let [t, n] = this.windowRange();
		return e >= t && e <= n;
	}
	setWindow(e, t = this.span) {
		let n = Math.max(0, this.tps.length - 1), r = Math.max(0, Math.min(n, Math.round(e))), i = Math.max(1, Math.min(Math.max(1, this.tps.length), Math.round(t)));
		if (r === this.center && i === this.span) return;
		this.center = r, this.span = i, this.el.span.value = String(i), this.el.spanVal.textContent = String(i), this.selected && !this.inScope(this.selected) && (this.selected = null), this.commit(.18);
		let [a, o] = this.windowRange();
		this.opts.onWindow?.(a, o);
	}
	computeActivity() {
		for (let e of this.nodes.values()) {
			if (e.type === v) {
				e.act = +!!this.inWindow(e.index);
				continue;
			}
			let t = 0;
			for (let n of this.adj.get(e.id)) {
				let e = this.nodes.get(n);
				e.type === v && this.inWindow(e.index) && t++;
			}
			e.act = t;
		}
		for (let e of this.nodes.values()) {
			if (e.type === v) continue;
			let t = 0;
			for (let n of this.adj.get(e.id)) {
				let e = this.nodes.get(n);
				(e.type === v ? e.act : e.act > 0) && t++;
			}
			e.sdeg = t;
		}
	}
	inScope(e) {
		return e.type === v || e.act > 0;
	}
	scopedNeighbours(e) {
		let t = /* @__PURE__ */ new Set();
		for (let n of this.adj.get(e.id)) {
			let e = this.nodes.get(n);
			(e.type === v ? this.inWindow(e.index) : e.act > 0 && this.visible(e)) && t.add(n);
		}
		return t;
	}
	visible(e) {
		return e.type === v ? !0 : this.solo.size ? this.solo.has(e.type) || this.solo.has(e.level) || this.solo.has(e.id) : !this.hiddenLevels.has(e.level) && !this.hiddenTypes.has(e.type) && !this.hiddenNodes.has(e.id);
	}
	frame() {
		for (let e of this.tps) e && (e.fx += (e.tx - e.fx) * .16, e.x = e.fx, e.y = e.fy, Math.abs(e.tx - e.fx) > .5 && this.reheat(.3));
		let e = this.sim.nodes();
		for (let t of e) if (t.linear && t.type !== v) {
			let [e, n] = this.beatSpan(t);
			t.bx0 = e, t.bx1 = n, t.fx = t.x = (e + n) / 2, t.fy = t.y = this.beatY;
		}
		let t = this.selected ?? this.hover, n = t ? this.scopedNeighbours(t) : null;
		for (let r of e) {
			let e = r.act ? Math.min(30, 3 + 2.6 * Math.sqrt(r.sdeg ?? 0)) : 2.6, i = r.act ? 7 : 4, a = t && r !== t && !n.has(r.id) ? .12 : r.act ? .95 : .28;
			r.r += ((r.type === v ? i : e) - r.r) * .14, r.a += (a - r.a) * .14;
		}
		let r = this.edgeG.clear(), i = this.nodeG.clear(), a = new Set(e);
		this.topG.clear();
		let o = [
			!1,
			!1,
			!1
		];
		for (let e of [
			0,
			1,
			2
		]) {
			for (let n of this.links) {
				let i = n.source, s = n.target;
				if (!a.has(i) || !a.has(s) || !this.anchored && n.tp || i.type === v && !i.act || s.type === v && !s.act) continue;
				let c = t && (i === t || s === t), l = i.act > 0 && s.act > 0;
				(c ? 2 : +!!l) === e && (r.moveTo(i.x, i.y).lineTo(s.x, s.y), o[e] = !0);
			}
			o[e] && r.stroke([
				{
					width: .6,
					color: 6583435,
					alpha: t ? .03 : .07
				},
				{
					width: .9,
					color: 10466520,
					alpha: t ? .08 : .2
				},
				{
					width: 1.4,
					color: 16777215,
					alpha: .7
				}
			][e]);
		}
		for (let n of [...e].sort((e, t) => e.act - t.act)) {
			if (n.type === v && !this.anchored) continue;
			let e = T(n), r = n.act > 0, a = n.x, o = n.y;
			if (n.linear && n.type !== v) {
				let t = Math.max(n.r * 2, n.bx1 - n.bx0 + n.r * 2);
				i.roundRect(a - t / 2, o - n.r, t, n.r * 2, n.r).fill({
					color: w(e, E(n, r), r ? 62 : 42),
					alpha: n.a * .85
				});
			} else if (n.type === v) {
				let e = w(0, E(n, r), r ? 60 : 40);
				r && i.circle(a, o, n.r + 6).fill({
					color: w(0, 90, 55),
					alpha: .14
				}), i.circle(a, o, n.r + 1.5).fill({
					color: 725024,
					alpha: n.a
				}).stroke({
					width: 2.2,
					color: e,
					alpha: n.a
				}), i.circle(a, o, Math.max(1.6, n.r * .38)).fill({
					color: e,
					alpha: n.a
				});
			} else if (b(n.type)) {
				let e = n === t ? this.topG : i, s = this.bb(n), c = r ? 15659252 : 9080988, l = a - s.w / 2, u = o + s.h / 2;
				if (s.dot) {
					e.circle(a, o, 4.5).fill({
						color: c,
						alpha: n.a
					}), (n === this.selected || n === this.hover) && e.circle(a, o, 7).stroke({
						width: 1.5,
						color: 16777215,
						alpha: .9
					});
					continue;
				}
				let d = Math.min(1, n.a * 4), f = [
					l + 9,
					u - 1,
					l + 3,
					u + 7,
					l + 19,
					u - 1
				];
				e.roundRect(l, o - s.h / 2, s.w, s.h, 9).fill({
					color: 725024,
					alpha: d
				}), e.poly(f).fill({
					color: 725024,
					alpha: d
				}), e.roundRect(l, o - s.h / 2, s.w, s.h, 9).fill({
					color: c,
					alpha: n.a
				}), e.poly(f).fill({
					color: c,
					alpha: n.a
				}), (n === this.selected || n === this.hover) && e.roundRect(l - 2.5, o - s.h / 2 - 2.5, s.w + 5, s.h + 5, 11).stroke({
					width: 1.5,
					color: 16777215,
					alpha: .9
				});
				continue;
			} else r && n.a > .5 && i.circle(a, o, n.r + 5).fill({
				color: w(e, 90, 64),
				alpha: .12
			}), i.circle(a, o, n.r).fill({
				color: w(e, E(n, r), r ? n.type === v ? 86 : 62 : 42),
				alpha: n.a
			});
			(n === this.selected || n === this.hover) && i.circle(a, o, n.r + 2.5).stroke({
				width: 1.5,
				color: 16777215,
				alpha: .9
			});
		}
		this.drawLabels(e, t, n);
	}
	drawLabels(e, t, n) {
		let i = this.world.scale.x, a = [];
		if (this.anchored) for (let e of this.tps) e && e.act && a.push({
			n: e,
			s: String(e.index + 1),
			pinned: !0
		});
		let o = /* @__PURE__ */ new Set();
		if (t) {
			b(t.type) || o.add(t);
			for (let e of n) {
				let t = this.nodes.get(e);
				t.type !== v && !b(t.type) && this.visible(t) && o.add(t);
			}
		} else for (let t of e.filter((e) => e.type !== v && !b(e.type) && e.act).sort((e, t) => t.r - e.r).slice(0, 16)) o.add(t);
		for (let e of o) a.push({
			n: e,
			s: e.label.length > 30 ? e.label.slice(0, 29) + "…" : e.label,
			pinned: !1
		});
		for (; this.labelPool.length < a.length;) {
			let e = new r({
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
			n.text !== e.s && (n.text = e.s), n.scale.set(1 / i);
			let r = this.labOff.get(e.n.id) ?? {
				ox: 0,
				oy: 0
			};
			this.labOff.set(e.n.id, r);
			let a = e.n.x, o = e.pinned ? e.n.y + 20 / i : e.n.y - e.n.r - 9 / i;
			return {
				...e,
				t: n,
				o: r,
				ax: a,
				ay: o,
				w: n.width + 10 / i,
				h: n.height + 4 / i
			};
		}), c = new Set(s.filter((e) => !e.pinned).map((e) => e.n)), l = !1;
		for (let t of e) {
			if (b(t.type)) {
				let e = this.bb(t);
				t.lw !== e.w / 2 && (t.lw = e.w / 2, t.lh = 0, l = !0);
				continue;
			}
			let e = c.has(t) ? s.find((e) => e.n === t) : null, n = e ? e.w / 2 : 0, r = e ? e.h + 9 : 0;
			(Math.abs((t.lw ?? 0) - n) > 4 || Math.abs((t.lh ?? 0) - r) > 4) && (t.lw = n, t.lh = r, l = !0);
		}
		if (l && (this.selected || !this.hover) && (this.refreshCollide(), this.reheat(.12)), t) {
			for (let e of s) if (!e.pinned && e.n !== t && Math.hypot(e.o.ox, e.o.oy) < 1 / i) {
				let n = e.ax - t.x, r = e.ay - t.y, a = Math.hypot(n, r) || 1;
				e.o.ox = n / a * 24 / i, e.o.oy = r / a * 24 / i;
			}
		}
		let u = (t ? 8 : 4) / i, d = t ? 14 : 4;
		for (let e = 0; e < d; e++) for (let e = 0; e < s.length; e++) for (let n = e + 1; n < s.length; n++) {
			let r = s[e], i = s[n], a = i.ax + i.o.ox - (r.ax + r.o.ox), o = i.ay + i.o.oy - (r.ay + r.o.oy), c = (r.w + i.w) / 2 + u - Math.abs(a), l = (r.h + i.h) / 2 + u - Math.abs(o);
			if (c <= 0 || l <= 0) continue;
			let d = r.pinned || r.n === t ? 0 : 1, f = i.pinned || i.n === t ? 0 : 1;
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
		let f = t ? .995 : .82, p = 420 / i, m = this.leaderG.clear();
		this.labelPool.forEach((e, r) => {
			let a = s[r];
			if (e.visible = !!a, !a) return;
			a.o.ox = Math.max(-p, Math.min(p, a.o.ox * f)), a.o.oy = Math.max(-p, Math.min(p, a.o.oy * f));
			let o = Math.max(12 + a.w / 2, Math.min(this.W - 12 - a.w / 2, a.ax + a.o.ox)), c = Math.max(12 + a.h / 2, Math.min(this.H - 12 - a.h / 2, a.ay + a.o.oy));
			a.o.ox = o - a.ax, a.o.oy = c - a.ay;
			let l = o, u = c, d = t && a.n !== t && !n.has(a.n.id);
			e.position.set(l, u), e.alpha = d ? .25 : a.pinned ? .8 : 1, a.pinned || (Math.hypot(a.o.ox, a.o.oy) > 6 / i && m.moveTo(a.n.x, a.n.y).lineTo(l, u + a.h / 2 - 2 / i).stroke({
				width: 1 / i,
				color: 9740480,
				alpha: .35
			}), t && m.roundRect(l - a.w / 2, u - a.h / 2, a.w, a.h, 4 / i).fill({
				color: 725024,
				alpha: .78
			}));
		});
		let h = this._bubbleText ??= [], g = e.filter((e) => b(e.type) && e.a > .15);
		for (; h.length < g.length;) {
			let e = new r({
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
			e.anchor.set(.5, .5), this.labels.addChild(e), h.push(e);
		}
		h.forEach((e, r) => {
			let i = g[r];
			if (e.visible = !!i, !i) return;
			if (i === t) {
				e.visible = !1;
				return;
			}
			let a = this.bb(i);
			a.dot ? e.visible = !1 : (e.text !== a.L && (e.text = a.L), e.style.wordWrapWidth = a.w - 10, e.style.fontSize !== a.fs && (e.style.fontSize = a.fs, e.style.lineHeight = a.lh), e.position.set(i.x, i.y), e.alpha = i.a * (t && i !== t && !n.has(i.id) ? .35 : 1));
		});
		let _ = this.topText;
		if (_.visible = !1, t && b(t.type)) {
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
			if (r.type === v && !this.anchored) continue;
			let i = Math.hypot(r.x - e.x, r.y - e.y);
			if (r.linear && r.type !== v && Math.abs(r.y - e.y) < r.r + 4 && e.x >= r.bx0 - r.r && e.x <= r.bx1 + r.r && (i = 0), b(r.type)) {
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
			}, e.setPointerCapture(n.pointerId);
		}), e.addEventListener("pointermove", (n) => {
			if (!t) {
				this._mouse = this.toWorld(n), this.reheat(.03);
				let t = this.hit(this.toWorld(n));
				t !== this.hover && (this.hover = t, e.style.cursor = t ? "pointer" : "default");
				return;
			}
			let r = n.clientX - t.x, i = n.clientY - t.y;
			if (Math.abs(r) + Math.abs(i) > 3 && (t.moved = !0), t.node && t.moved) {
				let e = this.toWorld(n);
				t.node.fx = e.x, t.node.fy = e.y, this.reheat(.15);
			}
		}), e.addEventListener("pointerup", (e) => {
			t?.node && (t.node.fx = void 0, t.node.fy = void 0), t && !t.moved && this.select(this.hit(this.toWorld(e))), t = null;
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
			r = !0, this.el.bar.setPointerCapture(e.pointerId), this.setWindow(n(e));
		}), this.el.bar.addEventListener("pointermove", (e) => {
			r && this.setWindow(n(e));
		}), this.el.bar.addEventListener("pointerup", () => {
			r = !1;
		}), this.el.bar.addEventListener("wheel", (e) => {
			e.preventDefault(), this.glide(e);
		}, { passive: !1 }), this.el.span.addEventListener("input", () => this.setWindow(this.center, Number(this.el.span.value))), window.addEventListener("keydown", (e) => {
			let t = e.target.tagName;
			t !== "INPUT" && t !== "TEXTAREA" && (e.key === "ArrowRight" && this.setWindow(this.center + 1), e.key === "ArrowLeft" && this.setWindow(this.center - 1), e.key === "ArrowUp" && this.setWindow(this.center, this.span + 1), e.key === "ArrowDown" && this.setWindow(this.center, this.span - 1), e.key === "Escape" && this.select(null));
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
			r === "level" && a(this.hiddenLevels), r === "type" && a(this.hiddenTypes), r === "node" && a(this.hiddenNodes), r === "solo" && a(this.solo), r === "fold" ? (a(this.open), this.renderVis()) : (r === "tps" && (this.anchored = !this.anchored), r === "reset" && (this.hiddenLevels.clear(), this.hiddenTypes.clear(), this.hiddenNodes.clear(), this.solo.clear(), this.anchored = !0), this.commit(.5));
		}), this.el.detail.addEventListener("click", (e) => {
			let t = e.target.closest("[data-node]");
			if (!t) return;
			let n = this.nodes.get(t.dataset.node);
			n?.type === v && this.setWindow(n.index), this.select(n ?? null);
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
		this.selected = e, this.renderDetail(), this.renderVis(), this.reheat(e ? .35 : .15), this.opts.onSelect?.(e ? {
			id: e.id,
			type: e.type,
			index: e.index
		} : null);
	}
	stats() {
		return {
			nodes: this.nodes.size - this.tps.length,
			edges: this.links.length,
			timepoints: this.tps.length
		};
	}
	selectById(e) {
		if (e == null) return this.select(null), !0;
		let t = this.nodes.get(e);
		return !t || !this.inScope(t) ? !1 : (this.select(t), !0);
	}
	setRadial(e) {
		this.anchored !== !e && (this.anchored = !e, this.commit(.5));
	}
	setVisibility(e) {
		e.solo && (this.solo = new Set(e.solo)), e.hideLevels && (this.hiddenLevels = new Set(e.hideLevels)), e.hideTypes && (this.hiddenTypes = new Set(e.hideTypes)), e.hideNodes && (this.hiddenNodes = new Set(e.hideNodes)), this.commit(.3);
	}
	snapshot() {
		let [e, t] = this.windowRange(), n = [...this.nodes.values()].filter((e) => e.type !== v && this.inScope(e) && this.visible(e)), r = {};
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
		return [...this.nodes.values()].filter((t) => t.type !== v && (!e || this.inScope(t))).map((e) => ({
			id: e.id,
			type: e.type,
			label: e.label
		}));
	}
	renderBar() {
		let e = this.tps.length;
		if (!e) {
			this.el.win.style.opacity = this.el.thumb.style.opacity = "0";
			return;
		}
		let t = this.el.track.getBoundingClientRect(), n = this.el.bar.getBoundingClientRect(), r = (r) => t.left - n.left + r / Math.max(e - 1, 1) * t.width, [i, a] = this.windowRange();
		this.el.win.style.opacity = this.el.thumb.style.opacity = "1";
		let o = {
			type: "spring",
			stiffness: 420,
			damping: 38
		};
		l(this.el.win, {
			left: `${r(i)}px`,
			width: `${Math.max(3, r(a) - r(i))}px`
		}, o), l(this.el.thumb, { left: `${r(this.center)}px` }, o);
		let s = this.stats();
		this.el.hud.style.display = "none", `${s.nodes}${s.edges}${i + 1}${a + 1}${e}`;
	}
	open = /* @__PURE__ */ new Set();
	renderVis() {
		let e = {};
		for (let t of this.nodes.values()) if (t.type !== v && t.act > 0) {
			let n = t.level;
			(e[n] ??= {})[t.type] = (e[n][t.type] ?? 0) + 1;
		}
		for (let t of this.nodes.values()) if (t.type !== v) {
			let n = t.level;
			(e[n] ??= {})[t.type] ??= 0;
		}
		let t = (e) => e ? "<svg viewBox=\"0 0 24 24\" class=\"size-4\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\"><path d=\"M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z\"/><circle cx=\"12\" cy=\"12\" r=\"3\"/></svg>" : "<svg viewBox=\"0 0 24 24\" class=\"size-4\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\"><path d=\"M3 3l18 18\"/><path d=\"M10.6 5.1A10 10 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6C3.7 8.4 2 12 2 12s3.5 7 10 7c1.9 0 3.6-.6 5-1.4\"/></svg>", n = (e) => `<button data-act="solo" data-key="${_(e)}" title="Solo (combine several)" class="grid size-6 place-items-center rounded-md text-[11px] font-bold transition-colors ${this.solo.has(e) ? "bg-solo text-ink-900" : "bg-ink-800 text-ink-500 hover:text-ink-100"}">S</button>`, r = (e, n, r) => `<button data-act="${e}" data-key="${_(n)}" title="${r ? "Hide" : "Show"}" class="grid size-6 place-items-center rounded-md transition-colors ${r ? "bg-ink-800 text-ink-100 hover:bg-ink-700" : "bg-transparent text-ink-500 hover:text-ink-300"}">${t(r)}</button>`, i = [...u, ...e.U ? ["U"] : []], a = this.solo.size > 0;
		this.el.vis.innerHTML = `
      <div class="mb-2 flex items-center gap-2 text-[10px] font-semibold uppercase tracking-[.18em] text-ink-300">Tracks
        <span class="normal-case tracking-normal text-ink-500">in view only</span>
        <button data-act="reset" class="ml-auto normal-case tracking-normal text-focus hover:underline">reset</button></div>
      <div class="space-y-1">
      <div class="flex items-center gap-2 rounded-lg bg-ink-900 px-2 py-1.5">
        <span class="size-6 shrink-0"></span><span class="grid size-3 place-items-center rounded-full border-2 border-[#e5484d]"><span class="size-1 rounded-full bg-[#e5484d]"></span></span><span class="flex-1 font-medium">Time points</span>
        <i class="not-italic tabular-nums text-ink-500">${this.windowRange()[1] - this.windowRange()[0] + 1}</i>
        <span class="size-6"></span>${r("tps", "", this.anchored)}</div>
      ${i.map((t) => {
			let i = Object.entries(e[t] ?? {}).sort(), o = i.reduce((e, [, t]) => e + t, 0), s = f[t];
			if (!i.length) return "";
			let c = !this.hiddenLevels.has(t), l = this.open.has(t);
			return `<div class="rounded-lg bg-ink-900 ${(a ? this.solo.has(t) || i.some(([e]) => this.solo.has(e)) : c) ? "" : "opacity-50"}">
          <div class="flex items-center gap-2 px-2 py-1.5">
            <button data-act="fold" data-key="${t}" title="${l ? "Collapse" : "Expand"} node types" class="grid size-6 shrink-0 place-items-center rounded-md border transition-colors ${l ? "border-focus/60 bg-focus/15 text-focus" : "border-ink-700 bg-ink-800 text-ink-300 hover:border-ink-500 hover:text-ink-100"}">
              <svg viewBox="0 0 24 24" class="size-4 transition-transform duration-200 ${l ? "rotate-90" : ""}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg></button>
            <span class="size-2.5 rounded-full" style="background:hsl(${s} 75% 60%)"></span>
            <button data-act="fold" data-key="${t}" class="flex-1 truncate text-left font-medium">${t === "U" ? "Unassigned" : `${t} · ${d[t]}`}</button>
            <i class="not-italic tabular-nums ${o ? "text-ink-300" : "text-ink-500"}">${o}</i>${n(t)}${r("level", t, c)}
          </div>
          ${l ? `<div class="space-y-0.5 pb-1.5 pl-8 pr-2">${i.map(([e, i]) => {
				let o = c && !this.hiddenTypes.has(e), s = this.open.has("t:" + e), l = s ? [...this.nodes.values()].filter((t) => t.type === e && t.act > 0).sort((e, t) => (t.sdeg ?? 0) - (e.sdeg ?? 0) || e.label.localeCompare(t.label)) : [];
				return `<div class="flex items-center gap-2 rounded-md px-1 py-0.5 hover:bg-ink-800 ${(a ? this.solo.has(e) || this.solo.has(t) : o) ? "" : "opacity-50"}">
              <button data-act="fold" data-key="t:${_(e)}" title="${s ? "Hide" : "Show"} each ${_(m(e))}" class="grid size-5 shrink-0 place-items-center rounded text-ink-400 hover:text-ink-100"><svg viewBox="0 0 24 24" class="size-3.5 transition-transform duration-200 ${s ? "rotate-90" : ""}" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg></button>
              <span class="size-2 rounded-full" style="background:hsl(${g(e)} 80% 62%)"></span><button data-act="fold" data-key="t:${_(e)}" class="flex-1 truncate text-left capitalize">${_(m(e))}</button>
              <i class="not-italic tabular-nums ${i ? "text-ink-300" : "text-ink-500"}">${i}</i>${n(e)}${r("type", e, o)}</div>
            ${s ? `<div class="ml-6 max-h-56 space-y-px overflow-y-auto border-l border-ink-700 pl-2">${l.length ? l.map((i) => {
					let s = o && !this.hiddenNodes.has(i.id), c = this.selected?.id === i.id;
					return `<div class="flex items-center gap-1.5 rounded px-1 py-px ${c ? "bg-focus/15" : "hover:bg-ink-800"} ${(a ? this.solo.has(i.id) || this.solo.has(e) || this.solo.has(t) : s) ? "" : "opacity-50"}">
                <button data-pick="${_(i.id)}" title="Select" class="flex-1 truncate text-left text-[11px] ${c ? "text-focus" : "text-ink-200"}">${_(i.label)}</button>
                <i class="not-italic tabular-nums text-[10px] text-ink-500" title="connections">${i.sdeg ?? 0}</i>${n(i.id)}${r("node", i.id, s)}</div>`;
				}).join("") : "<div class=\"px-1 py-0.5 text-[11px] text-ink-500\">none in view</div>"}</div>` : ""}`;
			}).join("")}</div>` : ""}
        </div>`;
		}).join("")}</div>`;
	}
	renderDetail() {
		let e = this.selected;
		if (!e) {
			this.el.detail.innerHTML = "<div class=\"mt-6 text-center text-ink-500\">Click a node to inspect it<div class=\"mt-2 text-[11px]\">← → move through time · ↑ ↓ more / fewer in view · scroll to step through time</div></div>";
			return;
		}
		let t = [...this.scopedNeighbours(e)].map((e) => this.nodes.get(e)), n = {};
		for (let e of t) (n[e.type] ??= []).push(e);
		let r = (n[v] ?? []).sort((e, t) => e.index - t.index);
		delete n[v];
		let i = T(e), a = Object.entries(e.props ?? {}).filter(([, e]) => e !== void 0 && typeof e != "object");
		this.el.detail.innerHTML = `
      <div class="text-[10px] font-bold uppercase tracking-[.18em]" style="color:hsl(${i} 80% 72%)">${e.type === v ? "Time point " + (e.index + 1) : _(e.level + " · " + m(e.type))}</div>
      <div class="mt-1 text-[15px] font-semibold leading-snug">${_(e.label)}</div>
      <div class="mt-1 text-ink-300">${t.length} connections${e.type === v ? "" : ` · in ${r.length} time point${r.length === 1 ? "" : "s"}`}</div>
      ${a.length ? `<div class="mt-3 space-y-1">${a.map(([e, t]) => `<div class="flex gap-2 border-b border-ink-700 pb-1"><span class="min-w-16 text-ink-500">${_(e)}</span><span>${_(t)}</span></div>`).join("")}</div>` : ""}
      ${r.length ? `<div class="mt-4 mb-1 text-[10px] uppercase tracking-[.18em] text-ink-300">Time points</div><div class="flex flex-wrap gap-1">${r.map((e) => `<button data-node="${e.id}" class="min-w-7 rounded-full border px-2 py-0.5 tabular-nums transition-colors ${this.inWindow(e.index) ? "border-ink-100 bg-ink-100 text-ink-900" : "border-ink-700 text-ink-300 hover:border-ink-300"}">${e.index + 1}</button>`).join("")}</div>` : ""}
      ${Object.entries(n).map(([e, t]) => `<div class="mt-4 mb-1 flex items-center gap-2 text-[10px] uppercase tracking-[.18em] text-ink-300"><span class="size-2 rounded-full" style="background:hsl(${g(e)} 80% 62%)"></span>${_(m(e))} · ${t.length}</div>
        ${t.slice(0, 40).map((e) => `<button data-node="${e.id}" class="block w-full truncate rounded px-2 py-0.5 text-left hover:bg-ink-800">${_(e.label)}</button>`).join("")}${t.length > 40 ? `<div class="px-2 text-ink-500">+${t.length - 40} more</div>` : ""}`).join("")}`;
	}
};
//#endregion
export { D as GraphNavigator, u as LEVELS, f as LEVEL_HUE, d as LEVEL_NAMES, h as TYPE_HUE, _ as esc, p as levelOf, g as typeHue, m as typeName };
