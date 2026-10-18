import { Tiktoken as e } from "js-tiktoken/lite";
import t from "js-tiktoken/ranks/cl100k_base";
//#region src/source-view.ts
var n = (e) => e.replace(/[&<>"']/g, (e) => ({
	"&": "&amp;",
	"<": "&lt;",
	">": "&gt;",
	"\"": "&quot;",
	"'": "&#39;"
})[e]), r = 4, i = class {
	el;
	text;
	tps;
	onPick;
	mode = "engine";
	info = "";
	units = [];
	ctxEls = [];
	lo = 0;
	hi = 0;
	constructor(e, t, n, r = () => {}) {
		this.el = e, this.text = t, this.tps = n, this.onPick = r, e.classList.add("sa-source-view"), e.onclick = (e) => {
			let t = e.target.closest("[data-tp]");
			t && r(Number(t.dataset.tp));
		}, this.render();
	}
	setMode(e) {
		this.mode = e, this.render(), this.focus(this.lo, this.hi);
	}
	render() {
		this.units = [], this.ctxEls = [], this.mode === "engine" ? this.renderEngine() : this.renderSpec();
	}
	renderEngine() {
		let e = this.text, t = this.tps, i = t.length ? e.slice(0, t[0].start ?? 0).trim() : e, a = i ? `<div class="src-head">${n(i)}</div>` : "";
		t.forEach((i, o) => {
			let s = i.start ?? 0, c = i.end ?? s, l = e.slice(s, c), u = t[o - 1], d = t[o + 1], f = d ? Math.min(l.length, (d.overlap_prev ?? 0) * r) : 0, p = u ? Math.min(l.length - f, (u.overlap_next ?? 0) * r) : 0, m = l.slice(0, p), h = l.slice(p, l.length - f), g = l.slice(l.length - f);
			a += `<div class="src-unit ${o % 2 ? "b" : "a"}" data-tp="${o}" data-u="${o}">
        <div class="src-tag"><span>TP ${o + 1}</span><span>${n(i.label)}</span><span>~${i.est_tokens ?? Math.round(l.length / r)} tok incl. overlap</span></div>${m ? `<span class="src-ctx" data-ctx="${o}" data-of="${o - 1}">${n(m)}</span>` : ""}${n(h)}${g ? `<span class="src-ctx" data-ctx="${o}" data-of="${o + 1}">${n(g)}</span>` : ""}</div>`;
		}), this.el.innerHTML = a, this.el.querySelectorAll("[data-u]").forEach((e) => {
			let n = Number(e.dataset.u);
			this.units.push({
				el: e,
				start: t[n].start ?? 0,
				end: t[n].end ?? 0,
				tp: n
			});
		}), this.el.querySelectorAll("[data-ctx]").forEach((e) => this.ctxEls.push({
			el: e,
			owner: Number(e.dataset.ctx),
			of: Number(e.dataset.of)
		})), this.info = `${t.length} reasoning windows (scene + ~${t[1]?.overlap_prev ?? 200} tok overlap) · ~${Math.round(this.text.length / r).toLocaleString()} tok est.`;
	}
	renderSpec() {
		let r = new e(t), i = r.encode(this.text), a = [], o = [];
		for (let e of i) {
			o.push(e);
			let t = r.decode(o);
			t.includes("�") || (a.push(t), o = []);
		}
		o.length && a.push(r.decode(o));
		let s = "", c = 0;
		for (let e = 0; e * 25 < a.length; e++) {
			let t = a.slice(e * 25, (e + 1) * 25).join(""), r = c;
			c += t.length;
			let i = Math.max(0, this.tps.findIndex((e) => (e.start ?? 0) <= r && r < (e.end ?? 0)));
			s += `<span class="src-slice ${e % 2 ? "b" : "a"}" data-tp="${i}" data-u="${e}" data-s="${r}" data-e="${c}" title="slice ${e + 1} · tokens ${e * 25 + 1}–${Math.min(a.length, (e + 1) * 25)}">${n(t)}</span>`;
		}
		this.el.innerHTML = s, this.el.querySelectorAll("[data-u]").forEach((e) => this.units.push({
			el: e,
			start: Number(e.dataset.s),
			end: Number(e.dataset.e),
			tp: Number(e.dataset.tp)
		})), this.info = `${i.length.toLocaleString()} tokens · ${this.units.length} time points of 25 tokens · cl100k_base`;
	}
	focus(e, t) {
		this.lo = e, this.hi = t;
		let n = this.tps[e]?.start ?? 0, r = this.tps[t]?.end ?? 0, i;
		for (let a of this.units) {
			let o = this.mode === "engine" ? a.tp >= e && a.tp <= t : a.end > n && a.start < r;
			a.el.classList.toggle("in", o), o && (i ??= a.el);
		}
		for (let n of this.ctxEls) n.el.classList.toggle("lent", n.of >= e && n.of <= t && !(n.owner >= e && n.owner <= t));
		i?.scrollIntoView({
			block: "start",
			behavior: "smooth"
		});
	}
};
//#endregion
export { i as SourceView };
