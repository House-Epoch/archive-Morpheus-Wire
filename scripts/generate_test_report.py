#!/usr/bin/env python3
"""Generate the canonical ``Test_report`` — an HTML/Chromium-rendered PDF that
mechanically records a full pipeline run for local testing.

This is the rich, image-bearing companion to the text-only
``generate_full_pipeline_outputs_log_report.py``. Both draw from the SAME
structured intake (``observability.pipeline_intake.collect_observability``) so
they can never disagree or develop coverage gaps. This renderer adds what a
text PDF cannot:

  * every image as a scaled-down **thumbnail** (frames, cast, locations, props);
  * the narrative graph drawn as a **strawman** (skeletal node-link diagram);
  * the **frames table** — one row per frame: its input text + a thumbnail of
    the generated frame;
  * a per-phase breakdown (labels, inputs, API send/receive, outputs, handoffs);
  * the full API send/receive trace and continuity-contact ledger.

Layout: standard **US-Letter** page with a comfortable **6px** padding from the
edges (CSS ``@page`` + a 6px PDF margin). Rendered with headless Chromium
(reusing the repo's Playwright launch convention); if Chromium is unavailable it
falls back to an fpdf2 build so a report is always produced.

The PDF is an **artifact** (gitignored under ``docs/tests/``); only this
generator and its wiring are tracked.
"""

from __future__ import annotations

import argparse
import base64
import html
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_APP_ROOT = Path(os.getenv("MORPHEUSWIRE_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
if str(_APP_ROOT) not in sys.path:
    sys.path.insert(0, str(_APP_ROOT))

from observability.pipeline_intake import (  # noqa: E402
    PipelineObservability,
    collect_observability,
)

# Default output location for local test reports (gitignored artifacts).
DEFAULT_TEST_REPORTS_DIR = Path(
    os.getenv("MORPHEUSWIRE_TEST_REPORTS_DIR", str(_APP_ROOT / "docs" / "tests"))
)

# Thumbnail longest-edge in px: small enough to keep the PDF light, crisp enough
# to read a frame at a glance.
FRAME_THUMB_EDGE = 360
GALLERY_THUMB_EDGE = 240


# ── helpers ──────────────────────────────────────────────────────────────────

def _esc(value: Any, limit: int | None = None) -> str:
    text = str(value if value is not None else "")
    if limit is not None and len(text) > limit:
        text = text[:limit] + f" …(+{len(text) - limit} chars)"
    return html.escape(text, quote=True)


def _thumb_data_uri(path: Path, *, max_edge: int) -> str | None:
    """Downscale an image to a base64 JPEG data URI (self-contained in the PDF)."""
    try:
        from PIL import Image  # lazy: Pillow is a hard dep but keep import local
    except Exception:  # noqa: bare-except-ok
        return None
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            im.thumbnail((max_edge, max_edge))
            buf = io.BytesIO()
            # Deliberately LOW-quality thumbnails: the report is a mechanical
            # full collection of every media artifact, so per-image weight must
            # stay tiny for the PDF to remain shippable.
            im.save(buf, format="JPEG", quality=55, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: bare-except-ok - a bad image must never break the report
        return None


import re as _re

_BASE64_BLOB_RE = _re.compile(r"data:image/[a-zA-Z+]+;base64,[A-Za-z0-9+/=\\]{64,}")
_BARE_B64_RE = _re.compile(r"[A-Za-z0-9+/]{400,}={0,2}")


def _strip_binary(text: str) -> str:
    """Remove base64 image payloads from API bodies. Prompt TEXT is never
    truncated — but binary blobs are not prompts; the actual images appear as
    thumbnails in the Reference/Location/Frames sections."""
    text = _BASE64_BLOB_RE.sub("[image payload omitted — see thumbnail sections]", text)
    return _BARE_B64_RE.sub("[binary payload omitted]", text)


def _read_text(path: Path, limit: int | None = None) -> str:
    """Read a text artifact for the disclosure. Default is UNTRUNCATED — the
    report contract is the complete data; the page grows down, never sideways."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
        if limit is not None and len(text) > limit:
            return text[:limit] + f" …(+{len(text) - limit} chars)"
        return text
    except Exception:  # noqa: bare-except-ok
        return ""


def _launch_browser(play):
    """Launch Chromium for HTML->PDF, mirroring pipeline/handlers/location_grid.

    Prefers system Chromium/Chrome (already in the prod image) then the bundled
    browser. Kept inline so this module imports without Playwright installed
    (the fpdf2 fallback path must work in lean environments).
    """
    launch_kwargs = {"args": ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"]}
    errors: list[str] = []
    for channel in ("chromium", "chrome"):
        try:
            return play.chromium.launch(channel=channel, **launch_kwargs)
        except Exception as exc:  # noqa: bare-except-ok - try next channel / bundled
            errors.append(f"{channel}: {exc}")
    return play.chromium.launch(**launch_kwargs)


# ── strawman graph (skeletal node-link SVG) ──────────────────────────────────

def _strawman_svg(obs: PipelineObservability) -> str:
    """A skeletal node-link diagram of the narrative graph: scenes -> frames ->
    locations, with cast/props as a compact entity legend. Outlined (no-fill)
    boxes = the 'strawman' look. Derived structurally from scenes/frames/images
    so it works even when graph['edges'] is empty (it usually is)."""
    W = 800
    frames = obs.frames

    def _node_ids(value: Any, id_keys: tuple[str, ...]) -> list[str]:
        if isinstance(value, dict):
            return [str(key) for key in value if str(key).strip()]
        if isinstance(value, (list, tuple, set)):
            result: list[str] = []
            for item in value:
                if isinstance(item, dict):
                    node_id = next((item.get(key) for key in id_keys if item.get(key)), "")
                else:
                    node_id = item
                text = str(node_id or "").strip()
                if text:
                    result.append(text)
            return result
        return []

    scenes = _node_ids(obs.scenes, ("scene_id", "id", "name")) or sorted(
        {f.scene_id for f in frames if f.scene_id}
    )
    locations = _node_ids(obs.locations, ("location_id", "id", "name")) or sorted(
        {f.location_id for f in frames if f.location_id and f.location_id != "-"}
    )

    # Cap the frames drawn so the diagram stays skeletal; the table shows them all.
    max_frames = 24
    drawn = frames[:max_frames]
    overflow = len(frames) - len(drawn)

    pad = 12
    scene_y, frame_y, loc_y = 30, 116, 210
    box = {"sw": 120, "sh": 30, "fw": 56, "fh": 24, "lw": 130, "lh": 30}

    def _x_positions(n: int, item_w: int) -> list[float]:
        if n <= 0:
            return []
        usable = W - 2 * pad
        if n == 1:
            return [pad + (usable - item_w) / 2]
        step = (usable - item_w) / (n - 1)
        return [pad + i * step for i in range(n)]

    scene_x = {s: x for s, x in zip(scenes, _x_positions(len(scenes), box["sw"]))}
    loc_x = {l: x for l, x in zip(locations, _x_positions(len(locations), box["lw"]))}
    frame_xs = _x_positions(len(drawn), box["fw"])

    parts: list[str] = []
    height = loc_y + box["lh"] + 40
    parts.append(
        f'<svg viewBox="0 0 {W} {height}" width="100%" xmlns="http://www.w3.org/2000/svg" '
        f'font-family="Helvetica,Arial,sans-serif" class="strawman">'
    )
    parts.append('<style>'
                 '.nbox{fill:none;stroke:#41506b;stroke-width:1}'
                 '.sbox{stroke:#7a3b8f}.lbox{stroke:#2f7d6b}'
                 '.nlbl{font-size:9px;fill:#1b2230}.edge{stroke:#aeb9cc;stroke-width:0.8;fill:none}'
                 '.rowlbl{font-size:9px;fill:#7a86a0;font-weight:bold}'
                 '</style>')
    parts.append(f'<text x="{pad}" y="16" class="rowlbl">SCENES ({len(scenes)})</text>')
    parts.append(f'<text x="{pad}" y="{frame_y - 12}" class="rowlbl">FRAMES ({len(frames)})</text>')
    parts.append(f'<text x="{pad}" y="{loc_y - 10}" class="rowlbl">LOCATIONS ({len(locations)})</text>')

    def _cx(x: float, w: float) -> float:
        return x + w / 2

    # edges: frame -> its scene (up) and frame -> its location (down)
    for fx, fr in zip(frame_xs, drawn):
        if fr.scene_id in scene_x:
            sx = _cx(scene_x[fr.scene_id], box["sw"])
            parts.append(f'<path class="edge" d="M{_cx(fx, box["fw"]):.1f},{frame_y} '
                         f'C{_cx(fx, box["fw"]):.1f},{frame_y - 30} {sx:.1f},{scene_y + box["sh"] + 30} '
                         f'{sx:.1f},{scene_y + box["sh"]:.1f}"/>')
        if fr.location_id in loc_x:
            lx = _cx(loc_x[fr.location_id], box["lw"])
            parts.append(f'<path class="edge" d="M{_cx(fx, box["fw"]):.1f},{frame_y + box["fh"]} '
                         f'C{_cx(fx, box["fw"]):.1f},{frame_y + box["fh"] + 30} {lx:.1f},{loc_y - 30} '
                         f'{lx:.1f},{loc_y:.1f}"/>')

    # scene nodes
    for s, x in scene_x.items():
        parts.append(f'<rect class="nbox sbox" x="{x:.1f}" y="{scene_y}" rx="4" width="{box["sw"]}" height="{box["sh"]}"/>')
        parts.append(f'<text class="nlbl" x="{_cx(x, box["sw"]):.1f}" y="{scene_y + 19}" text-anchor="middle">{_esc(s, 18)}</text>')
    # frame nodes
    for fx, fr in zip(frame_xs, drawn):
        parts.append(f'<rect class="nbox" x="{fx:.1f}" y="{frame_y}" rx="3" width="{box["fw"]}" height="{box["fh"]}"/>')
        parts.append(f'<text class="nlbl" x="{_cx(fx, box["fw"]):.1f}" y="{frame_y + 16}" text-anchor="middle">{_esc(fr.frame_id, 8)}</text>')
    if overflow > 0:
        parts.append(f'<text class="nlbl" x="{W - pad}" y="{frame_y + 16}" text-anchor="end">+{overflow} more</text>')
    # location nodes
    for l, x in loc_x.items():
        parts.append(f'<rect class="nbox lbox" x="{x:.1f}" y="{loc_y}" rx="4" width="{box["lw"]}" height="{box["lh"]}"/>')
        parts.append(f'<text class="nlbl" x="{_cx(x, box["lw"]):.1f}" y="{loc_y + 19}" text-anchor="middle">{_esc(l, 20)}</text>')

    parts.append("</svg>")
    return "".join(parts)


# ── HTML sections ────────────────────────────────────────────────────────────

_CSS = """
* { box-sizing: border-box; }
@page { size: Letter; margin: 0; }
html, body { margin: 0; padding: 0; }
body { font-family: Helvetica, Arial, sans-serif; color: #1b2230; font-size: 10px; line-height: 1.35; }
.doc { padding: 0; }
h1 { font-size: 17px; margin: 0 0 2px 0; }
h2 { font-size: 12.5px; margin: 14px 0 4px 0; color: #2c3650; border-bottom: 1px solid #d6dce8;
     padding-bottom: 2px; break-after: avoid; }
h3 { font-size: 10.5px; margin: 8px 0 2px 0; color: #3a4660; }
.muted { color: #6f7f9f; }
.chips { margin: 4px 0 2px 0; }
.chip { display: inline-block; border: 1px solid #c7d0e0; border-radius: 9px; padding: 1px 7px;
        margin: 1px 3px 1px 0; font-size: 8.5px; color: #34415c; }
/* Page-fit guarantees: fixed table layout + anywhere-wrapping means no cell,
   token, or image can ever push content past the Letter page edge — the page
   grows DOWN (length does not matter), never sideways. */
table { width: 100%; border-collapse: collapse; margin: 3px 0; table-layout: fixed; }
th, td { border: 1px solid #d6dce8; padding: 3px 5px; text-align: left; vertical-align: top;
         font-size: 8.6px; word-break: break-word; overflow-wrap: anywhere; }
th { background: #1b2230; color: #fff; font-size: 8.6px; }
img, svg { max-width: 100%; height: auto; }
tr, .card, .frame-row, .gitem, .api { break-inside: avoid; }
.section { break-inside: auto; }
img.thumb { display: block; border: 1px solid #c7d0e0; border-radius: 2px; }
.gallery { display: flex; flex-wrap: wrap; gap: 6px; }
.gitem { width: 118px; }
.gitem img { width: 118px; height: auto; }
.gcap { font-size: 7.6px; color: #6f7f9f; word-break: break-all; }
.card { border: 1px solid #d6dce8; border-radius: 4px; padding: 5px 7px; margin: 4px 0; }
.card.inactive { opacity: 0.65; border-style: dashed; }
.kv { font-size: 8.6px; }
.kv b { color: #34415c; }
.mono { font-family: "DejaVu Sans Mono", Menlo, monospace; font-size: 8px; white-space: pre-wrap;
        word-break: break-word; overflow-wrap: anywhere; background: #f5f7fb;
        border: 1px solid #e3e8f1; border-radius: 3px; padding: 3px 5px; margin: 2px 0; }
.present { color: #1e8449; } .absent { color: #b03a2e; }
.tag-engine { color: #1e8449; } .tag-llm { color: #b9770e; } .tag-fallback { color: #b03a2e; }
/* Full prompt text: NO truncation, NO height clamp — the box grows vertically
   to fit the entire prompt so the complete input data is always present. */
.ftxt { font-size: 8.2px; }
.refthumbs { display: flex; flex-wrap: wrap; gap: 4px; margin: 3px 0; }
.refthumb { width: 104px; }
.refthumb img { width: 104px; height: auto; border: 1px solid #c7d0e0; border-radius: 2px; }
.refcap { font-size: 7px; color: #6f7f9f; word-break: break-all; }
.refcap.loc { color: #2f7d6b; font-weight: bold; }
.refcap.cast { color: #7a3b8f; } .refcap.prop { color: #b9770e; }
td.frametext { width: 46%; }
.pass { color: #1e8449; } .fail { color: #b03a2e; } .skip { color: #7f8c8d; }
.strawman { border: 1px solid #e3e8f1; border-radius: 4px; background: #fcfdff; }
"""


def _section_header(obs: PipelineObservability, *, title: str, extra: dict[str, Any] | None = None) -> str:
    counts = obs.summary_counts()
    chips = [
        ("phases", counts["phase_count"]),
        ("frames", counts["frame_count"]),
        ("images", counts["image_count"]),
        ("api calls", counts["prompt_call_count"]),
        ("contacts", counts["directional_contact_count"]),
        ("events", counts["event_count"]),
        ("media refs", counts["media_reference_count"]),
    ]
    chip_html = "".join(f'<span class="chip">{_esc(k)}: <b>{_esc(v)}</b></span>' for k, v in chips)
    drift = obs.tod_drift_scenes
    drift_html = (f'<div class="chip" style="border-color:#b03a2e;color:#b03a2e">TOD drift: '
                  f'{_esc(", ".join(drift))}</div>') if drift else ""
    rows = [
        f"<h1>{_esc(title)}</h1>",
        f'<div class="muted">Project <b>{_esc(obs.project_id)}</b> &middot; job {_esc(obs.job_key)} '
        f'&middot; generated {_esc(datetime.now(timezone.utc).isoformat(timespec="seconds"))}</div>',
        f'<div class="muted" style="font-size:8px">{_esc(obs.project_dir)}</div>',
        f'<div class="chips">{chip_html}{drift_html}</div>',
    ]
    for key, val in (extra or {}).items():
        rows.append(f'<div class="kv"><b>{_esc(key)}:</b> {_esc(val)}</div>')
    return "\n".join(rows)


def _phases_section(obs: PipelineObservability) -> str:
    out = ['<div class="section"><h2>Pipeline Phases (labels &middot; inputs &middot; API &middot; outputs)</h2>']
    for ph in obs.phases:
        cls = "card" if ph.active else "card inactive"
        out.append(f'<div class="{cls}">')
        status = "active" if ph.active else "no recorded activity"
        out.append(f'<h3>{_esc(ph.label)} <span class="muted">— {status} · '
                   f'{len(ph.events)} event(s) · {len(ph.api_calls)} API call(s)</span></h3>')

        def _fmt_artifacts(items: list[str]) -> str:
            spans = []
            for it in items:
                state = "present" if "(present" in it else "absent"
                spans.append(f'<span class="{state}">{_esc(it)}</span>')
            return " &middot; ".join(spans) if spans else '<span class="muted">—</span>'

        out.append(f'<div class="kv"><b>in &laquo;</b> {_fmt_artifacts(ph.inputs)}</div>')
        out.append(f'<div class="kv"><b>out &raquo;</b> {_fmt_artifacts(ph.outputs)}</div>')
        for call in ph.api_calls[:6]:
            model = call.get("model") or call.get("provider") or "?"
            kind = call.get("kind") or "call"
            out.append(f'<div class="kv muted">API · {_esc(kind)} · model={_esc(model)} · '
                       f'resp_len={_esc(len(str(call.get("response_text") or call.get("response") or "")))}</div>')
        for ev in ph.events[:6]:
            ev_name = ev.get("event") or ev.get("message") or ev.get("status") or "event"
            level = ev.get("level") or ev.get("severity") or ""
            out.append(f'<div class="kv muted">event · {_esc(level)} {_esc(ev_name, 120)}</div>')
        out.append("</div>")
    out.append("</div>")
    return "\n".join(out)


def _graph_section(obs: PipelineObservability) -> str:
    counts = {
        "scenes": len(obs.scenes),
        "frames": len(obs.frames),
        "cast": len(obs.cast),
        "locations": len(obs.locations),
        "props": len(obs.props),
        "edges": len(obs.edges),
    }
    chip_html = "".join(f'<span class="chip">{_esc(k)}: <b>{_esc(v)}</b></span>' for k, v in counts.items())
    cast_names = ", ".join(_esc(c) for c in list(obs.cast)[:12]) or "—"
    prop_names = ", ".join(_esc(p) for p in list(obs.props)[:12]) or "—"
    return (
        '<div class="section"><h2>Narrative Graph — Strawman</h2>'
        f'<div class="chips">{chip_html}</div>'
        f'{_strawman_svg(obs)}'
        f'<div class="kv muted">cast: {cast_names}</div>'
        f'<div class="kv muted">props: {prop_names}</div>'
        "</div>"
    )


def _inputs_section(obs: PipelineObservability) -> str:
    out = ['<div class="section"><h2>Stage Inputs (onboarding + source)</h2>']
    if obs.onboarding:
        rows = "".join(
            f"<tr><td>{_esc(k)}</td><td>{_esc(v)}</td></tr>"
            for k, v in obs.onboarding.items()
            if not isinstance(v, (dict, list))
        )
        out.append(f"<table><tr><th>field</th><th>value</th></tr>{rows}</table>")
    else:
        out.append('<div class="muted">No onboarding_config.json found.</div>')
    if obs.pitch:
        out.append("<h3>source_files/pitch.md</h3>")
        out.append(f'<div class="mono">{_esc(obs.pitch)}</div>')
    if obs.manifest_md:
        out.append("<h3>creative_output/manifest.md</h3>")
        out.append(f'<div class="mono">{_esc(obs.manifest_md)}</div>')
    out.append("</div>")
    return "\n".join(out)


def _ref_kind(rel: str) -> str:
    rs = rel.lower()
    if "/locations/" in rs or rs.startswith("locations/"):
        return "loc"
    if "/cast" in rs or rs.startswith("cast/"):
        return "cast"
    if "/props/" in rs or rs.startswith("props/"):
        return "prop"
    return ""


def _frames_section(obs: PipelineObservability) -> str:
    out = ['<div class="section"><h2>Frames — INPUT references + INPUT text + generated output</h2>']
    out.append('<div class="muted" style="font-size:8px">Each row shows exactly what was SENT to the '
               'image model (the input reference thumbnails — the dissected directional location cell + '
               'cast/prop state refs — and the full input prompt) alongside the generated OUTPUT frame, '
               'so drift between input reference and output is directly visible.</div>')
    if not obs.frames:
        out.append('<div class="muted">No frames in graph.</div></div>')
        return "\n".join(out)
    drift = set(obs.tod_drift_scenes)
    out.append("<table><tr>"
               "<th style='width:30px'>#</th>"
               "<th style='width:120px'>scene · tod · cam · loc</th>"
               "<th style='width:118px'>OUTPUT frame</th>"
               "<th style='width:230px'>INPUT references (what was sent)</th>"
               "<th class='frametext'>INPUT text (full prompt)</th></tr>")
    for fr in obs.frames:
        # OUTPUT: the generated frame
        thumb = _thumb_data_uri(obs.project_dir / fr.composed_image_rel, max_edge=FRAME_THUMB_EDGE) if fr.composed_image_rel else None
        out_html = (f'<img class="thumb" style="width:112px;height:auto" src="{thumb}"/>'
                    if thumb else '<span class="muted">no image (pending)</span>')

        # INPUT references: thumbnail each reference image actually sent, labeled
        # by kind so the dissected directional LOCATION cell is obvious.
        ref_html_parts: list[str] = []
        for rel in fr.references:
            uri = _thumb_data_uri(obs.project_dir / rel, max_edge=GALLERY_THUMB_EDGE)
            kind = _ref_kind(rel)
            cap = Path(rel).name
            if uri:
                ref_html_parts.append(
                    f'<div class="refthumb"><img src="{uri}"/>'
                    f'<div class="refcap {kind}">{_esc(cap)}</div></div>'
                )
            else:
                ref_html_parts.append(f'<div class="refthumb"><div class="refcap absent">MISSING {_esc(cap)}</div></div>')
        refs_html = (f'<div class="refthumbs">{"".join(ref_html_parts)}</div>'
                     if ref_html_parts else '<span class="absent">NO input references attached</span>')

        tod = f'<span class="absent">{_esc(fr.time_of_day)}*</span>' if fr.scene_id in drift else _esc(fr.time_of_day)
        meta = (f"<b>{_esc(fr.frame_id)}</b><br>{_esc(fr.scene_id)}<br>tod: {tod}<br>"
                f"cam: <b>{_esc(fr.camera_facing)}</b><br>loc: {_esc(fr.location_id)}")
        if fr.cast_ids:
            meta += f"<br>cast: {_esc(', '.join(fr.cast_ids))}"
        if fr.dialogue:
            meta += f'<br><span class="muted">{len(fr.dialogue)} dialogue</span>'

        # INPUT text: the FULL assembled prompt — no truncation.
        input_text = fr.input_prompt or fr.shot_description or fr.action_summary
        model_line = f'<div class="kv muted">model: {_esc(fr.model)}</div>' if fr.model else ""
        out.append(
            f"<tr><td>{_esc(fr.sequence_index)}</td>"
            f"<td>{meta}<div class='kv muted'>{_esc(fr.status)}</div></td>"
            f"<td>{out_html}</td>"
            f"<td>{refs_html}</td>"
            f'<td class="frametext">{model_line}<div class="ftxt mono">{_esc(input_text)}</div></td></tr>'
        )
    out.append("</table></div>")
    return "\n".join(out)


def _api_section(obs: PipelineObservability) -> str:
    out = ['<div class="section"><h2>API Operations — send &raquo; / &laquo; receive</h2>']
    calls = obs.prompt_calls
    if not calls:
        out.append('<div class="muted">No prompts.jsonl captured. Run with MORPHEUSWIRE_PROMPT_TRACE_DIR set '
                   '(the test harness + probe set it automatically) to record every LLM/media call.</div></div>')
        return "\n".join(out)
    from collections import Counter
    kinds = Counter(str(c.get("kind") or "?") for c in calls)
    out.append('<div class="chips">' + "".join(
        f'<span class="chip">{_esc(k)}: <b>{_esc(n)}</b></span>' for k, n in kinds.items()) + "</div>")
    # The disclosure contract: ALL operations, not a sampled tail.
    for c in calls:
        kind = c.get("kind") or "call"
        caller = c.get("caller") or "-"
        model = c.get("model") or c.get("provider") or "-"
        err = c.get("error")
        sent = c.get("prompt") or c.get("input") or c.get("messages") or ""
        sent_s = _strip_binary(sent if isinstance(sent, str) else json.dumps(sent, default=str, ensure_ascii=False))
        recv = c.get("response_text") or c.get("response") or c.get("output") or ""
        recv_s = _strip_binary(recv if isinstance(recv, str) else json.dumps(recv, default=str, ensure_ascii=False))
        hdr = f'{_esc(kind)} · caller={_esc(caller)} · model={_esc(model)}'
        if err:
            hdr += ' · <span class="absent">ERROR</span>'
        out.append(f'<div class="api"><h3>{hdr}</h3>')
        out.append(f'<div class="kv"><b>&raquo; sent</b></div><div class="mono">{_esc(sent_s)}</div>')
        out.append(f'<div class="kv"><b>&laquo; received</b></div><div class="mono">{_esc(recv_s)}</div>')
        if err:
            out.append(f'<div class="mono absent">{_esc(err)}</div>')
        out.append("</div>")
    out.append("</div>")
    return "\n".join(out)


def _contacts_section(obs: PipelineObservability) -> str:
    out = ['<div class="section"><h2>Continuity Contacts (engine | llm | fallback)</h2>']
    dist = obs.contact_source_distribution
    if not dist:
        out.append('<div class="muted">No continuity_contacts.jsonl captured.</div></div>')
        return "\n".join(out)
    out.append("<table><tr><th>contact point</th><th>engine</th><th>llm</th><th>fallback</th><th>other</th></tr>")
    for cp in sorted(dist):
        c = dist[cp]
        other = sum(v for k, v in c.items() if k not in ("engine", "llm", "fallback"))
        out.append(
            f'<tr><td>{_esc(cp)}</td>'
            f'<td class="tag-engine">{_esc(c.get("engine", 0))}</td>'
            f'<td class="tag-llm">{_esc(c.get("llm", 0))}</td>'
            f'<td class="tag-fallback">{_esc(c.get("fallback", 0))}</td>'
            f'<td>{_esc(other)}</td></tr>'
        )
    out.append("</table></div>")
    return "\n".join(out)


_GALLERY_LABELS = {
    "frames": "frames (generated output)",
    "cast": "cast composites (base)",
    "cast_variants": "cast STATE variants (per-wardrobe)",
    "locations": "locations (PRIMARY grid)",
    "location_variants": "location DIRECTIONAL cells (dissected: loc_<id>_<dir>)",
    "props": "props (base)",
    "prop_variants": "prop STATE variants",
}


def _gallery_section(obs: PipelineObservability) -> str:
    out = ['<div class="section"><h2>Image Gallery (all renders, thumbnailed)</h2>']
    out.append('<div class="muted" style="font-size:8px">The DIRECTIONAL cells are the dissected '
               'single-direction crops of each location grid, stored + referenced as independent files '
               '(locations/variants/loc_&lt;id&gt;_&lt;north|east|south|west&gt;.png).</div>')
    any_img = False
    # Order surfaces the dissected directional cells right after the primary grid
    # so the split is visually obvious.
    for kind in ("frames", "locations", "location_variants", "cast", "cast_variants", "props", "prop_variants"):
        items = obs.images.get(kind) or {}
        if not items:
            continue
        label = _GALLERY_LABELS.get(kind, kind)
        out.append(f"<h3>{_esc(label)} ({len(items)})</h3><div class='gallery'>")
        for key, rel in items.items():
            uri = _thumb_data_uri(obs.project_dir / rel, max_edge=GALLERY_THUMB_EDGE)
            if not uri:
                continue
            any_img = True
            out.append(f'<div class="gitem"><img src="{uri}"/><div class="gcap">{_esc(key)}</div></div>')
        out.append("</div>")
    if not any_img:
        out.append('<div class="muted">No images discovered on disk.</div>')
    out.append("</div>")
    return "\n".join(out)


def _events_section(obs: PipelineObservability) -> str:
    if not obs.events:
        return ""
    out = ['<div class="section"><h2>Event Timeline</h2><table>'
           '<tr><th style="width:150px">ts</th><th style="width:70px">level</th>'
           '<th style="width:110px">phase</th><th>event</th></tr>']
    for row in obs.events[-120:]:
        ts = row.get("ts") or row.get("created_at") or row.get("timestamp") or ""
        ev = row.get("event") or row.get("message") or row.get("status") or "event"
        level = row.get("level") or row.get("severity") or ""
        phase = row.get("phase") or row.get("active_phase") or ""
        out.append(f"<tr><td>{_esc(str(ts)[:23])}</td><td>{_esc(level)}</td>"
                   f"<td>{_esc(phase)}</td><td>{_esc(ev, 160)}</td></tr>")
    out.append("</table></div>")
    return "\n".join(out)


def _tests_section(tests: list[dict[str, Any]] | None) -> str:
    if not tests:
        return ""
    passed = sum(1 for t in tests if t.get("outcome") == "passed")
    failed = sum(1 for t in tests if t.get("outcome") == "failed")
    skipped = sum(1 for t in tests if t.get("outcome") == "skipped")
    total_dur = sum(float(t.get("duration", 0) or 0) for t in tests)
    out = [f'<div class="section"><h2>Test Outcomes</h2>'
           f'<div class="chips"><span class="chip pass">passed: <b>{passed}</b></span>'
           f'<span class="chip fail">failed: <b>{failed}</b></span>'
           f'<span class="chip skip">skipped: <b>{skipped}</b></span>'
           f'<span class="chip">{total_dur:.2f}s</span></div>'
           '<table><tr><th>test</th><th style="width:60px">outcome</th><th style="width:54px">dur(s)</th></tr>']
    for t in tests:
        outcome = str(t.get("outcome", ""))
        cls = "pass" if outcome == "passed" else "fail" if outcome == "failed" else "skip"
        out.append(f'<tr><td>{_esc(str(t.get("nodeid", ""))[-90:])}</td>'
                   f'<td class="{cls}">{_esc(outcome)}</td>'
                   f'<td>{float(t.get("duration", 0) or 0):.3f}</td></tr>')
    out.append("</table>")
    fails = [t for t in tests if t.get("outcome") in ("failed", "error") and t.get("detail")]
    for t in fails:
        out.append(f'<h3 class="fail">{_esc(str(t.get("nodeid", ""))[-90:])}</h3>'
                   f'<div class="mono">{_esc(t.get("detail", ""), 1600)}</div>')
    out.append("</div>")
    return "\n".join(out)


def _logs_section(obs: PipelineObservability) -> str:
    if not obs.log_tails:
        return ""
    out = ['<div class="section"><h2>Log Tails</h2>']
    for rel, text in obs.log_tails[:10]:
        out.append(f'<h3>{_esc(rel)}</h3><div class="mono">{_esc(text, 2400)}</div>')
    out.append("</div>")
    return "\n".join(out)


def _rep_wave_section(obs: PipelineObservability) -> str:
    """Stage-2 node-REP AGENT-TO-AGENT communications: the field sensitivities one
    frame-contract agent raised for adjacent agents/nodes to honor (eye-line,
    continuity, shot rhythm), the reconciled decisions, and the tier-call summary.
    The visible inter-agent message log (phase2_node_rep_wave.json / _summary.json)."""
    wave = obs.rep_wave or {}
    summary = obs.rep_summary or {}
    if not wave and not summary:
        return ""
    out = ['<div class="section"><h2>Agent-to-Agent Communications (Stage-2 node-REP wave)</h2>']
    out.append('<div class="muted" style="font-size:8px">Each frame-contract agent emits '
               'sensitivities \u2014 fields it needs adjacent agents/nodes to preserve. The '
               'deterministic REP wave reconciles them into applied adjustments. This is the '
               'inter-agent message log.</div>')
    chips = [
        ("protocol", wave.get("protocol", "-")),
        ("waves", wave.get("wave_count", "-")),
        ("scenes", wave.get("scenes", "-")),
        ("frames", wave.get("frames", "-")),
        ("sensitivities", wave.get("sensitivities_reported", len(wave.get("sensitivities") or []))),
        ("adjustments", len(wave.get("adjustments_applied") or []) if isinstance(wave.get("adjustments_applied"), list) else wave.get("adjustments_applied", "-")),
    ]
    out.append('<div class="chips">' + "".join(
        f'<span class="chip">{_esc(k)}: <b>{_esc(v)}</b></span>' for k, v in chips) + "</div>")
    tier = summary.get("tier_calls") or {}
    if tier:
        out.append("<h3>Tier calls (T0 spatial/set \u2192 T1 stage/prose \u2192 T2 frame contracts \u2192 REP wave)</h3>")
        rows = "".join(f"<tr><td>{_esc(k)}</td><td>{_esc(v)}</td></tr>" for k, v in tier.items() if v)
        out.append(f"<table><tr><th>tier metric</th><th>count</th></tr>{rows}</table>")
    sens = [s for s in (wave.get("sensitivities") or []) if isinstance(s, dict)]
    if sens:
        out.append(f"<h3>Sensitivities raised ({len(sens)}) \u2014 agent \u2192 target</h3>")
        out.append("<table><tr>"
                   "<th style='width:120px'>from agent</th><th style='width:120px'>node</th>"
                   "<th style='width:64px'>severity</th><th style='width:120px'>field</th>"
                   "<th>proposed (\u2192 target) \u00b7 reason</th><th style='width:46px'>applied</th></tr>")
        for s in sens:
            applied = s.get("applied")
            ac = "present" if applied else "absent"
            tgt = s.get("communication_target") or s.get("relation_axis") or ""
            body = (f"<b>\u2192 {_esc(tgt)}</b> {_esc(s.get('proposed_value'))}"
                    f"<div class='kv muted'>{_esc(s.get('reason'))}</div>")
            out.append(
                f"<tr><td>{_esc(s.get('agent_id'))}</td>"
                f"<td>{_esc(s.get('node_id'))}</td>"
                f"<td>{_esc(s.get('severity'))}</td>"
                f"<td>{_esc(s.get('field'))}</td>"
                f"<td>{body}</td>"
                f"<td class='{ac}'>{'yes' if applied else 'no'}</td></tr>"
            )
    decisions = [d for d in (wave.get("decisions") or []) if isinstance(d, dict)]
    if decisions:
        out.append(f"<h3>Reconciled decisions ({len(decisions)})</h3>")
        for d in decisions:
            out.append(f'<div class="kv">{_esc(d.get("node_id") or d.get("field") or "")}: '
                       f'{_esc(d.get("decision") or d.get("resolution") or d.get("value"))}</div>')
    out.append("</div>")
    return "\n".join(out)


def _directional_section(obs: PipelineObservability) -> str:
    """Directional-engine OPS: the deterministic per-frame blocking the engine
    solved \u2014 top-down schematic + camera-POV render per frame (with renderer
    provenance: real 3D capture vs svg raster) \u2014 plus the engine/llm/fallback
    contact-source split. Where the engine's spatial decisions are shown."""
    from collections import Counter

    blocking = obs.directional_blocking or {}
    dist = obs.contact_source_distribution
    if not blocking and not dist:
        return ""
    out = ['<div class="section"><h2>Directional Engine Ops (per-frame blocking + source split)</h2>']
    out.append('<div class="muted" style="font-size:8px">The directional engine deterministically '
               'solves each frame\'s camera facing + cast/prop blocking from the room floorplan, then '
               'renders a top-down schematic and a camera-POV diagram \u2014 driving the dissected '
               'location cell + cast positions the image model receives.</div>')
    if dist:
        out.append("<h3>Contact-point source split (engine vs llm vs fallback)</h3>")
        out.append("<table><tr><th>contact point</th><th>engine</th><th>llm</th><th>fallback</th><th>other</th></tr>")
        for cp in sorted(dist):
            c = dist[cp]
            other = sum(v for k, v in c.items() if k not in ("engine", "llm", "fallback"))
            out.append(
                f'<tr><td>{_esc(cp)}</td>'
                f'<td class="tag-engine">{_esc(c.get("engine", 0))}</td>'
                f'<td class="tag-llm">{_esc(c.get("llm", 0))}</td>'
                f'<td class="tag-fallback">{_esc(c.get("fallback", 0))}</td>'
                f'<td>{_esc(other)}</td></tr>'
            )
        out.append("</table>")
    if blocking:
        # Which frames actually RECEIVED the camera-POV render as a generation
        # reference. The live frame path attaches the cam render ONLY when it is a
        # true 3D capture (resolve_frame_pov_reference(capture_only=True)); an SVG
        # top-down fallback is filtered out and never reaches the image model \u2014 so a
        # render existing on disk does NOT mean it was sent. Cross-reference the
        # actual frame prompts' reference_images to tell the difference.
        attached: set[str] = set()
        for fr in (obs.frames or []):
            # obs.frames holds FrameView dataclass instances (attrs, not dict keys).
            fid_fr = str(getattr(fr, "frame_id", "") or "")
            for ref in (getattr(fr, "reference_images", None) or []):
                rs = str(ref)
                if "blocking/" in rs or rs.endswith("_cam.png"):
                    attached.add(fid_fr)
                    break
        cam_prov = Counter(
            str((b.get("renderer") or {}).get("cam") or "missing")
            for b in blocking.values()
        )
        n_capture = cam_prov.get("capture", 0)
        n_svg = cam_prov.get("svg", 0)
        n_attached = sum(1 for fid in blocking if fid in attached)
        out.append(f"<h3>Per-frame blocking renders ({len(blocking)} frames)</h3>")
        out.append(
            '<div class="muted" style="font-size:8px">camera-POV provenance: '
            f"<b>{n_capture}</b> true 3D capture, <b>{n_svg}</b> SVG top-down fallback "
            f"(not a camera view). <b>{n_attached}/{len(blocking)}</b> frames actually "
            "fed a camera-POV render to image generation \u2014 only true captures are "
            "attached; SVG fallbacks and the top-down schematic are never sent.</div>"
        )
        out.append(
            "<table><tr><th style='width:54px'>frame</th>"
            "<th>top-down schematic<br><span class='muted'>debug only \u2014 never sent</span></th>"
            "<th>camera-POV render<br><span class='muted'>capture=sent \u00b7 svg=top-down fallback, NOT sent</span></th>"
            "<th style='width:96px'>sent to model?</th></tr>"
        )
        for fid in sorted(blocking):
            b = blocking[fid]
            r = b.get("renderer") or {}
            cam_src = str(r.get("cam") or "missing")
            td_src = str(r.get("topdown") or "missing")
            td = _thumb_data_uri(obs.project_dir / b["topdown"], max_edge=GALLERY_THUMB_EDGE) if b.get("topdown") else None
            cam = _thumb_data_uri(obs.project_dir / b["cam"], max_edge=GALLERY_THUMB_EDGE) if b.get("cam") else None
            td_html = (
                f'<img class="thumb" style="width:200px;height:auto" src="{td}"/>'
                f'<div class="refcap">top-down \u00b7 renderer={_esc(td_src)}</div>'
            ) if td else '<span class="muted">\u2014</span>'
            if cam:
                if cam_src == "capture":
                    cap, cls = "3D camera-POV (capture)", "present"
                elif cam_src == "svg":
                    cap, cls = "SVG top-down FALLBACK \u2014 not a camera view", "absent"
                else:
                    cap, cls = f"renderer={cam_src}", "muted"
                cam_html = (
                    f'<img class="thumb" style="width:200px;height:auto" src="{cam}"/>'
                    f'<div class="refcap {cls}">{_esc(cap)}</div>'
                )
            else:
                cam_html = '<span class="muted">\u2014</span>'
            if fid in attached:
                sent_html = '<span class="present">\u2713 camera-POV sent</span>'
            elif cam_src == "svg":
                sent_html = '<span class="absent">\u2717 svg \u2014 filtered, not sent</span>'
            else:
                sent_html = '<span class="muted">not attached</span>'
            out.append(
                f"<tr><td><b>{_esc(fid)}</b></td>"
                f"<td>{td_html}</td><td>{cam_html}</td><td>{sent_html}</td></tr>"
            )
        out.append("</table>")
    out.append("</div>")
    return "\n".join(out)


# ── stage-ordered full mechanical disclosure ─────────────────────────────────
# The permanent Test_report contract: not a debrief — a complete mechanical
# collection of ALL operations in pipeline order. Every agent communication is
# logged per stage, and every media artifact (references, grids, cells,
# directional planning renders, frames) appears INLINE where it was used, as a
# low-quality thumbnail.

_STAGE_BUCKETS: list[tuple[str, tuple[str, ...]]] = [
    ("stage1", ("phase_1", "phase1")),
    ("stage2", ("phase_2", "phase2")),
    ("stage3", ("phase_3", "phase3", "parser")),
    ("stage4", ("phase_4", "phase4", "location_grid", "cast_image", "prop", "reference")),
    ("stage5", ("phase_5", "phase5", "frame")),
    ("video", ("video",)),
]


def _stage_of_call(call: dict[str, Any]) -> str:
    caller = str(call.get("caller") or "").lower()
    kind = str(call.get("kind") or "").lower()
    for stage, needles in _STAGE_BUCKETS:
        if any(n in caller for n in needles):
            return stage
    # Sidecar replicate calls arrive caller="unknown"; classify media calls to
    # stage4/5 by kind so they are not lost from the disclosure.
    if "replicate" in kind:
        return "stage4"
    return "other"


def _agent_ops_html(calls: list[dict[str, Any]], *, body_limit: int | None = None) -> str:
    """EVERY agent communication in a bucket: sent » / « received, in order.
    UNTRUNCATED by default — the full prompt and full response, verbatim."""
    if not calls:
        return '<div class="muted">No agent communications captured for this stage.</div>'
    out: list[str] = []
    for i, c in enumerate(calls, 1):
        kind = c.get("kind") or "call"
        caller = c.get("caller") or "-"
        model = c.get("model") or c.get("provider") or "-"
        err = c.get("error")
        sent = c.get("system") or ""
        msgs = c.get("messages") or c.get("prompt") or c.get("input") or ""
        msgs_s = msgs if isinstance(msgs, str) else json.dumps(msgs, default=str, ensure_ascii=False)
        sent_s = _strip_binary(f"[system]\n{sent}\n\n[messages]\n{msgs_s}" if sent else msgs_s)
        recv = c.get("response_text") or c.get("response") or c.get("output") or ""
        recv_s = _strip_binary(recv if isinstance(recv, str) else json.dumps(recv, default=str, ensure_ascii=False))
        hdr = f"#{i} · {_esc(kind)} · agent={_esc(caller)} · model={_esc(model)}"
        if err:
            hdr += ' · <span class="absent">ERROR</span>'
        out.append(f'<div class="api"><h3>{hdr}</h3>')
        out.append(f'<div class="kv"><b>&raquo; sent</b></div><div class="mono">{_esc(sent_s, body_limit)}</div>')
        out.append(f'<div class="kv"><b>&laquo; received</b></div><div class="mono">{_esc(recv_s, body_limit)}</div>')
        if err:
            out.append(f'<div class="mono absent">{_esc(err)}</div>')
        out.append("</div>")
    return "\n".join(out)


def _visual_overview_section(obs: PipelineObservability) -> str:
    """FIRST section after the header: every generated frame + the scene boards
    as one visual strip, so the report's media is visible immediately instead of
    buried behind the agent-op text walls."""
    out = ['<div class="section"><h2>Visual Overview — generated frames + scene boards</h2>']
    any_img = False
    if obs.frames:
        out.append("<h3>Generated frames (output strip)</h3><div class='gallery'>")
        for fr in obs.frames:
            if not fr.composed_image_rel:
                continue
            uri = _thumb_data_uri(obs.project_dir / fr.composed_image_rel, max_edge=GALLERY_THUMB_EDGE)
            if uri:
                any_img = True
                out.append(f'<div class="gitem"><img src="{uri}"/>'
                           f'<div class="gcap">{_esc(fr.frame_id)} · cam {_esc(fr.camera_facing)}</div></div>')
        out.append("</div>")
    boards = sorted((obs.project_dir / "creative_output" / "stage2_grounding" / "frames" / "grounding").glob("*__board__*.png")) \
        if (obs.project_dir / "creative_output" / "stage2_grounding").exists() else []
    if boards:
        out.append("<h3>Stage-2 scene storyboard boards (3x3 planning strips)</h3><div class='gallery'>")
        for b in boards:
            uri = _thumb_data_uri(b, max_edge=FRAME_THUMB_EDGE)
            if uri:
                any_img = True
                out.append(f'<div class="gitem" style="width:180px"><img style="width:180px" src="{uri}"/>'
                           f'<div class="gcap">{_esc(b.name)}</div></div>')
        out.append("</div>")
    if not any_img:
        out.append('<div class="muted">No generated media found for this run.</div>')
    out.append("</div>")
    return "\n".join(out)


def _stage1_section(obs: PipelineObservability, calls: list[dict[str, Any]]) -> str:
    out = ['<div class="section"><h2>Stage 1 — Hermetic Manifest (agent ops + outputs)</h2>']
    out.append('<div class="muted" style="font-size:8px">Every Stage-1 agent communication in '
               'operation order, followed by the stage outputs (outline skeleton + manifest).</div>')
    out.append(_agent_ops_html(calls))
    for rel, label in (("creative_output/outline_skeleton.md", "outline_skeleton.md (stage output)"),
                       ("creative_output/manifest.md", "manifest.md (stage output)")):
        text = _read_text(obs.project_dir / rel)
        if text:
            out.append(f"<h3>{_esc(label)}</h3><div class='mono'>{_esc(text)}</div>")
    out.append("</div>")
    return "\n".join(out)


def _stage2_section(obs: PipelineObservability, calls: list[dict[str, Any]]) -> str:
    """Stage-2 node-REP: the per-wave PLANNING VISUALS first (the floorplan,
    solved camera-view, and 3x3 storyboard board each authoring agent receives),
    then ALL agent communications — with a per-call marker for whether grounding
    images were actually attached (the silent text-degrade is the bug signal)."""
    out = ['<div class="section"><h2>Stage 2 — node-REP (planning renders + agent ops per wave)</h2>']
    out.append('<div class="muted" style="font-size:8px">The synchronous frame-authoring loop: '
               'each round every agent receives its frame\'s top-down floorplan, its solved '
               'camera-view, and the scene\'s labeled 3x3 storyboard (all frames in the scene) so '
               'it plans cast (x,z) + camera against the other frames\' decisions. The grounding '
               'renders are shown here exactly as produced per wave.</div>')

    # (1) The grounding renders the agents plan against, grouped per frame.
    gdir = obs.project_dir / "creative_output" / "stage2_grounding" / "frames" / "grounding"
    renders = sorted(gdir.glob("*.png")) if gdir.exists() else []
    if renders:
        by_frame: dict[str, list[Path]] = {}
        for p in renders:
            stem = p.name
            key = stem.split("__board__")[0] if "__board__" in stem else stem.rsplit("_", 1)[0]
            by_frame.setdefault(key, []).append(p)
        out.append(f"<h3>Per-wave planning renders ({len(renders)} images)</h3>")
        for key in sorted(by_frame):
            out.append(f'<div class="kv"><b>{_esc(key)}</b></div><div class="gallery">')
            for p in sorted(by_frame[key]):
                uri = _thumb_data_uri(p, max_edge=GALLERY_THUMB_EDGE)
                if not uri:
                    continue
                kind = ("3x3 board" if "__board__" in p.name
                        else "camera view" if "camview" in p.name
                        else "floorplan" if "floorplan" in p.name else p.name)
                out.append(f'<div class="gitem"><img src="{uri}"/><div class="gcap">{_esc(kind)} · {_esc(p.name)}</div></div>')
            out.append("</div>")
    else:
        out.append('<div class="muted absent">No stage2_grounding renders found — the authoring '
                   'loop ran text-only (single-round legacy mode or rendering failed).</div>')

    # (2) Whether the images actually REACHED the agents (mechanical, from the
    # phase2_vision_grounding contacts; absence on a multi-round run means the
    # agents planned blind — the exact failure the text-only adapter caused).
    vision = [r for r in (obs.contacts or [])
              if r.get("contact_point") == "phase2_vision_grounding"]
    if vision:
        attached = sum(1 for r in vision if r.get("source") == "engine")
        degraded = sum(1 for r in vision if r.get("source") == "fallback")
        cls = "present" if degraded == 0 else "absent"
        out.append(f'<div class="kv"><b>Vision grounding delivery:</b> '
                   f'<span class="{cls}">{attached} turn(s) received images · '
                   f'{degraded} turn(s) DEGRADED to text</span></div>')
    elif renders:
        out.append('<div class="kv absent"><b>Vision grounding delivery:</b> no '
                   'phase2_vision_grounding contacts — renders were produced but there is no '
                   'evidence any agent received them (pre-fix run or blind adapter).</div>')

    # (3) Every Stage-2 agent communication, untruncated.
    out.append(f"<h3>Agent communications ({len(calls)})</h3>")
    out.append(_agent_ops_html(calls))
    out.append("</div>")
    return "\n".join(out)


def _location_build_section(obs: PipelineObservability) -> str:
    """Location building output per wave: per (sub)location — the generation
    INPUT (prompt JSON + floorplan), the returned primary 2x2 grid, and the four
    dissected cardinal cells, inline in build order."""
    prompts_dir = obs.project_dir / "locations" / "prompts"
    primary_dir = obs.project_dir / "locations" / "primary"
    variants_dir = obs.project_dir / "locations" / "variants"
    if not primary_dir.exists() and not prompts_dir.exists():
        return ""
    out = ['<div class="section"><h2>Location Building — per wave (input » grid » cells)</h2>']
    out.append('<div class="muted" style="font-size:8px">For each (sub)location wave: the exact '
               'generation input (prompt + floorplan geometry), the returned 2x2 directional grid, '
               'and the four dissected cardinal cells the frames consume.</div>')
    loc_ids: list[str] = sorted(p.stem for p in primary_dir.glob("*.png")) if primary_dir.exists() else []
    if not loc_ids and prompts_dir.exists():
        loc_ids = sorted(p.stem.replace("_location", "") for p in prompts_dir.glob("*_location.json"))
    for wave_idx, lid in enumerate(loc_ids, 1):
        out.append(f"<h3>wave {wave_idx} · {_esc(lid)}</h3>")
        pj = prompts_dir / f"{lid}_location.json"
        if pj.exists():
            try:
                data = json.loads(pj.read_text(encoding="utf-8"))
            except Exception:  # noqa: bare-except-ok
                data = {}
            prompt = str(data.get("prompt") or "")
            fp = data.get("floorplan")
            out.append(f'<div class="kv"><b>generation input ({_esc(pj.name)})</b></div>')
            out.append(f'<div class="mono">{_esc(prompt)}</div>')
            if fp:
                out.append(f'<div class="mono muted">floorplan: '
                           f'{_esc(json.dumps(fp, default=str, ensure_ascii=False))}</div>')
        grid = primary_dir / f"{lid}.png"
        cells = [(d, variants_dir / f"{lid}_{d}.png") for d in ("north", "east", "south", "west")]
        out.append('<div class="gallery">')
        guri = _thumb_data_uri(grid, max_edge=FRAME_THUMB_EDGE) if grid.exists() else None
        if guri:
            out.append(f'<div class="gitem"><img src="{guri}"/><div class="gcap">2x2 grid (returned)</div></div>')
        for d, cp in cells:
            if cp.exists():
                curi = _thumb_data_uri(cp, max_edge=GALLERY_THUMB_EDGE)
                if curi:
                    out.append(f'<div class="gitem"><img src="{curi}"/><div class="gcap">cell · {d}</div></div>')
            else:
                out.append(f'<div class="gitem"><div class="gcap absent">cell {d} MISSING</div></div>')
        out.append("</div>")
    if not loc_ids:
        out.append('<div class="muted">No location builds found.</div>')
    out.append("</div>")
    return "\n".join(out)


def _reference_inputs_section(obs: PipelineObservability) -> str:
    """EVERY reference image with its generation input: cast composites and
    state variants, prop bases and state variants — prompt sidecar inline with
    the output thumbnail."""
    out = ['<div class="section"><h2>Reference Images — inputs &raquo; outputs (all)</h2>']
    out.append('<div class="muted" style="font-size:8px">Each generated reference with the exact '
               'prompt that produced it (from the per-asset prompt sidecars).</div>')
    any_row = False

    def _row(img: Path, prompt_text: str, label: str) -> str:
        nonlocal any_row
        uri = _thumb_data_uri(img, max_edge=GALLERY_THUMB_EDGE) if img.exists() else None
        img_html = (f'<img class="thumb" style="width:120px;height:auto" src="{uri}"/>'
                    if uri else '<span class="absent">image missing</span>')
        any_row = True
        return (f"<tr><td style='width:128px'>{img_html}<div class='gcap'>{_esc(label)}</div></td>"
                f"<td class='mono' style='font-size:7px'>{_esc(prompt_text) or '<span class=muted>no prompt sidecar</span>'}</td></tr>")

    rows: list[str] = []
    # Cast composites (base identity sheets).
    cast_prompts = obs.project_dir / "cast" / "prompts"
    for pj in sorted(cast_prompts.glob("*_composite.json")) if cast_prompts.exists() else []:
        cid = pj.stem.replace("_composite", "")
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
            ptext = str(data.get("prompt") or json.dumps(data, default=str, ensure_ascii=False))
        except Exception:  # noqa: bare-except-ok
            ptext = _read_text(pj)
        rows.append(_row(obs.project_dir / "cast" / "composites" / f"{cid}_ref.png", ptext,
                         f"cast composite · {cid}"))
    # Cast state variants.
    cv_prompts = obs.project_dir / "cast" / "variants" / "prompts"
    for pt in sorted(cv_prompts.glob("*_prompt.txt")) if cv_prompts.exists() else []:
        stem = pt.name[: -len("_prompt.txt")]
        rows.append(_row(obs.project_dir / "cast" / "variants" / f"{stem}.png",
                         _read_text(pt), f"cast variant · {stem}"))
    # Prop bases.
    prop_prompts = obs.project_dir / "props" / "prompts"
    for pj in sorted(prop_prompts.glob("*_prop.json")) if prop_prompts.exists() else []:
        pid = pj.stem.replace("_prop", "")
        try:
            data = json.loads(pj.read_text(encoding="utf-8"))
            ptext = str(data.get("prompt") or json.dumps(data, default=str, ensure_ascii=False))
        except Exception:  # noqa: bare-except-ok
            ptext = _read_text(pj)
        rows.append(_row(obs.project_dir / "props" / "generated" / f"{pid}.png", ptext,
                         f"prop base · {pid}"))
    # Prop state variants.
    pv_prompts = obs.project_dir / "props" / "variants" / "prompts"
    for pt in sorted(pv_prompts.glob("*_prompt.txt")) if pv_prompts.exists() else []:
        stem = pt.name[: -len("_prompt.txt")]
        rows.append(_row(obs.project_dir / "props" / "variants" / f"{stem}.png",
                         _read_text(pt), f"prop variant · {stem}"))
    if rows:
        out.append("<table><tr><th style='width:128px'>output (thumb)</th><th>generation input (prompt)</th></tr>")
        out.extend(rows)
        out.append("</table>")
    if not any_row:
        out.append('<div class="muted">No reference prompt sidecars found.</div>')
    out.append("</div>")
    return "\n".join(out)


def _video_prompts_section(obs: PipelineObservability) -> str:
    """The staged video prompts (text only — no video is generated for tests):
    per frame, the full motion prompt + the references it stages."""
    vdir = obs.project_dir / "video" / "prompts"
    files = sorted(vdir.glob("*_video.json")) if vdir.exists() else []
    if not files:
        return ""
    out = ['<div class="section"><h2>Video Prompts — staged (no video generated)</h2>']
    out.append('<div class="muted" style="font-size:8px">The per-frame motion prompts staged for '
               'video generation: target model, duration, references, and the full prompt text.</div>')
    for vf in files:
        try:
            data = json.loads(vf.read_text(encoding="utf-8"))
        except Exception:  # noqa: bare-except-ok
            continue
        fid = str(data.get("frame_id") or vf.stem.replace("_video", ""))
        refs = str(data.get("reference_images") or "")
        meta = (f"target: {_esc(data.get('target_api'))} · duration: {_esc(data.get('duration'))}s · "
                f"shot: {_esc(data.get('shot_description'))}")
        # The staged input image is the composed frame — show it inline.
        in_img = str(data.get("input_image_path") or "")
        uri = _thumb_data_uri(obs.project_dir / in_img, max_edge=GALLERY_THUMB_EDGE) if in_img else None
        img_html = (f'<img class="thumb" style="width:112px;height:auto" src="{uri}"/>' if uri else "")
        out.append(f"<h3>{_esc(fid)}</h3><div class='kv muted'>{meta}</div>")
        out.append(f"<table><tr><td style='width:120px'>{img_html}<div class='gcap'>input frame</div></td>"
                   f"<td class='mono' style='font-size:7px'>{_esc(str(data.get('prompt') or ''))}"
                   f"<div class='kv muted'>refs: {_esc(refs)}</div></td></tr></table>")
    out.append("</div>")
    return "\n".join(out)


def _build_html(obs: PipelineObservability, *, title: str, tests: list[dict[str, Any]] | None) -> str:
    # Bucket every captured agent communication by pipeline stage so each stage
    # section logs ITS operations inline, in order.
    by_stage: dict[str, list[dict[str, Any]]] = {}
    for call in obs.prompt_calls or []:
        by_stage.setdefault(_stage_of_call(call), []).append(call)

    body = "\n".join(
        s for s in (
            _section_header(obs, title=title),
            _visual_overview_section(obs),
            _tests_section(tests),
            _phases_section(obs),
            _inputs_section(obs),
            # ── stage-ordered full mechanical disclosure ──
            _stage1_section(obs, by_stage.get("stage1", [])),
            _stage2_section(obs, by_stage.get("stage2", [])),
            _rep_wave_section(obs),
            _graph_section(obs),
            _location_build_section(obs),
            _reference_inputs_section(obs),
            _directional_section(obs),
            _frames_section(obs),
            _video_prompts_section(obs),
            _api_section(obs),
            _contacts_section(obs),
            _gallery_section(obs),
            _events_section(obs),
            _logs_section(obs),
        ) if s
    )
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{_CSS}</style></head>" \
           f"<body><div class='doc'>{body}</div></body></html>"


# ── render ───────────────────────────────────────────────────────────────────

def _console_safe_exception(exc: BaseException) -> str:
    """Return exception text that cannot fail on a legacy Windows console."""
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    return str(exc).encode(encoding, errors="backslashreplace").decode(encoding)

def _render_html_to_pdf(html_doc: str, output: Path) -> bool:
    """Render HTML to a US-Letter PDF with a 6px page margin via headless
    Chromium. Returns True on success, False if Chromium/Playwright is
    unavailable (caller falls back to fpdf2)."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: bare-except-ok
        print(f"[test_report] playwright unavailable ({_console_safe_exception(exc)}); using fpdf2 fallback")
        return False
    try:
        with sync_playwright() as play:
            browser = _launch_browser(play)
            try:
                page = browser.new_page()
                page.set_content(html_doc, wait_until="load")
                page.pdf(
                    path=str(output),
                    prefer_css_page_size=True,
                    print_background=True,
                    margin={"top": "6px", "right": "6px", "bottom": "6px", "left": "6px"},
                )
            finally:
                browser.close()
        return output.exists() and output.stat().st_size > 0
    except Exception as exc:  # noqa: bare-except-ok
        print(f"[test_report] chromium render failed ({_console_safe_exception(exc)}); using fpdf2 fallback")
        return False


def _render_fpdf_fallback(obs: PipelineObservability, output: Path, *, title: str,
                          tests: list[dict[str, Any]] | None) -> None:
    """Minimal image-bearing fallback when Chromium is unavailable. Uses the
    shared StandardReportPDF base (US-Letter, width-safe) and embeds frame
    thumbnails. Not pixel-perfect — a guarantee that a report always exists."""
    from core.pdf_report import StandardReportPDF

    pdf = StandardReportPDF(title=title)
    pdf.add_page()
    counts = obs.summary_counts()
    pdf.heading(title)
    pdf.body(f"Project {obs.project_id} · job {obs.job_key} · "
             f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    pdf.body("counts: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
    if obs.tod_drift_scenes:
        pdf.body("TOD drift scenes: " + ", ".join(obs.tod_drift_scenes))

    pdf.heading("Pipeline Phases")
    for ph in obs.phases:
        pdf.body(f"{ph.label} — {'active' if ph.active else 'no activity'} · "
                 f"{len(ph.events)} events · {len(ph.api_calls)} api")
        for o in ph.outputs:
            pdf.body(f"   out: {o}")

    pdf.heading("Frames (input text + thumbnail)")

    def _frame_specific_text(raw: str) -> str:
        """Drop the shared hidden-instruction preamble (`{All text inside this
        bracket ...}`) so the 600-char excerpt shows THIS frame's content —
        the preamble is identical boilerplate on every frame and previously
        consumed the whole excerpt."""
        text = (raw or "").lstrip()
        if text.startswith("{"):
            _, brace, rest = text.partition("}")
            if brace and rest.strip():
                return rest.strip()
        return text

    for fr in obs.frames:
        pdf.body(f"{fr.frame_id} | scene={fr.scene_id} tod={fr.time_of_day} cam={fr.camera_facing} loc={fr.location_id}")
        if fr.composed_image_rel:
            try:
                img_path = obs.project_dir / fr.composed_image_rel
                from PIL import Image
                with Image.open(img_path) as im:
                    im = im.convert("RGB")
                    im.thumbnail((FRAME_THUMB_EDGE, FRAME_THUMB_EDGE))
                    buf = io.BytesIO()
                    im.save(buf, format="JPEG", quality=72)
                    buf.seek(0)
                pdf.image(buf, w=60)
            except Exception:  # noqa: bare-except-ok
                pass
        pdf.body("   " + _frame_specific_text(fr.input_prompt or fr.shot_description)[:600])

    if tests:
        pdf.heading("Test Outcomes")
        for t in tests:
            pdf.body(f"{t.get('outcome','')}: {str(t.get('nodeid',''))[-90:]} ({float(t.get('duration',0) or 0):.3f}s)")

    output.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(output))


def generate_test_report(
    *,
    output: Path,
    project_dir: Path | None = None,
    project_id: str = "",
    job_key: str = "",
    tests: list[dict[str, Any]] | None = None,
    title: str = "Morpheus Wire - Test Report",
    events_json: Path | None = None,
    api_logs_json: Path | None = None,
    subprocess_log: Path | None = None,
    prompts_jsonl: Path | None = None,
    continuity_jsonl: Path | None = None,
) -> dict[str, Any]:
    """Build the ``Test_report`` PDF. Returns a summary dict (counts + output +
    render engine used). ``project_dir`` is optional: when omitted (e.g. a unit
    test session that produced no project) the report still records the test
    outcomes and an empty-project skeleton."""
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)

    if project_dir is not None:
        obs = collect_observability(
            project_dir=Path(project_dir),
            project_id=project_id,
            job_key=job_key,
            events_json=events_json,
            api_logs_json=api_logs_json,
            subprocess_log=subprocess_log,
            prompts_jsonl=prompts_jsonl,
            continuity_jsonl=continuity_jsonl,
        )
    else:
        # Empty skeleton: a tests-only report (no pipeline project this session).
        obs = collect_observability(project_dir=output.parent, project_id=project_id or "(no project)", job_key=job_key)
        obs.frames = []
        obs.images = {}
        obs.media_refs = []

    html_doc = _build_html(obs, title=title, tests=tests)
    engine = "chromium"
    if not _render_html_to_pdf(html_doc, output):
        engine = "fpdf2"
        _render_fpdf_fallback(obs, output, title=title, tests=tests)

    summary = obs.summary_counts()
    summary.update({"output": str(output), "render_engine": engine, "test_count": len(tests or [])})
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate the Test_report PDF for a pipeline project.")
    parser.add_argument("--project", type=Path, default=None, help="project directory to report on")
    parser.add_argument("--output", type=Path, default=None, help="output PDF path (default: docs/tests/Test_report_<id>_<ts>.pdf)")
    parser.add_argument("--project-id", default="")
    parser.add_argument("--job-key", default="")
    parser.add_argument("--prompts-jsonl", type=Path)
    parser.add_argument("--continuity-jsonl", type=Path)
    parser.add_argument("--events-json", type=Path)
    parser.add_argument("--api-logs-json", type=Path)
    args = parser.parse_args()

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    pid = args.project_id or (args.project.name if args.project else "session")
    output = args.output or (DEFAULT_TEST_REPORTS_DIR / f"Test_report_{pid}_{stamp}.pdf")

    summary = generate_test_report(
        output=output,
        project_dir=args.project,
        project_id=args.project_id,
        job_key=args.job_key,
        prompts_jsonl=args.prompts_jsonl,
        continuity_jsonl=args.continuity_jsonl,
        events_json=args.events_json,
        api_logs_json=args.api_logs_json,
    )
    print(json.dumps({"status": "ok", **summary}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
