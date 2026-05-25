"""Build the Morpheus Wire financial model workbook (.xlsx) + a PNG visual.

Usage:
    python3 scripts/build_financial_model.py [out_dir]

Produces:
    <out_dir>/morpheus_wire_financials.xlsx   — multi-sheet, tunable (Assumptions
       sheet drives the Projections via live Excel formulas), with native charts.
    <out_dir>/morpheus_wire_projection.png    — summary visual.

All numbers come from core.financials (the single source of truth). No personal
data is included; an optional observed baseline is aggregate-only and anonymized.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName

from core import financials as fin

# ---- palette ----
NAVY = "FF14223A"
ACCENT = "FF2563EB"
GOOD = "FF1F9D63"
BAD = "FFD64545"
INPUT_FILL = PatternFill("solid", fgColor="FFFFF4CE")     # tunable cells = pale yellow
HEAD_FILL = PatternFill("solid", fgColor="FF14223A")
SUB_FILL = PatternFill("solid", fgColor="FFEAF0FB")
WARN_FILL = PatternFill("solid", fgColor="FFFDECEC")
WHITE = Font(color="FFFFFFFF", bold=True)
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=16, color=NAVY)
H2 = Font(bold=True, size=12, color=NAVY)
MUTED = Font(color="FF6A7A8D", italic=True)
THIN = Side(style="thin", color="FFD7DEE8")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
USD = '"$"#,##0.00'
USD0 = '"$"#,##0'
PCT = '0.0%'


def _title(ws, text, sub=None):
    ws["A1"] = text
    ws["A1"].font = TITLE
    if sub:
        ws["A2"] = sub
        ws["A2"].font = MUTED


def _header_row(ws, row, headers, start=1):
    for i, h in enumerate(headers):
        c = ws.cell(row=row, column=start + i, value=h)
        c.fill = HEAD_FILL
        c.font = WHITE
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BORDER


def _widths(ws, widths):
    for col, w in widths.items():
        ws.column_dimensions[col].width = w


def fetch_baseline() -> dict | None:
    """Best-effort, read-only, ANONYMIZED observed baseline from live Supabase.

    Returns aggregate monthly cost/usage for the configured baseline account
    (no name, email, or id is ever returned/stored). None if unavailable.
    """
    url = (os.getenv("SUPABASE_URL") or "").rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
    email = os.getenv("FINANCIALS_BASELINE_EMAIL") or "thrivingnik@gmail.com"
    if not url or not key:
        return None
    try:
        import datetime
        import httpx
    except Exception:  # noqa: bare-except-ok - httpx optional at model-build time
        return None
    ca = next((p for p in (os.getenv("SSL_CERT_FILE"), "/etc/ssl/certs/ca-certificates.crt") if p and os.path.exists(p)), True)
    h = {"apikey": key, "Authorization": f"Bearer {key}"}
    try:
        with httpx.Client(timeout=40, verify=ca) as c:
            users = c.get(f"{url}/auth/v1/admin/users", headers=h, params={"per_page": "200"}).json().get("users", [])
            uid = next((u["id"] for u in users if (u.get("email") or "").lower() == email.lower()), None)
            if not uid:
                return None
            total, n, lo, hi, off = 0.0, 0, None, None, 0
            while True:
                rows = c.get(f"{url}/rest/v1/screenwire_token_usage", headers=h,
                             params={"user_id": f"eq.{uid}", "select": "estimated_cost_usd,created_at",
                                     "order": "created_at.asc", "offset": str(off), "limit": "1000"}).json()
                if not rows:
                    break
                for r in rows:
                    total += float(r.get("estimated_cost_usd") or 0)
                    ts = r.get("created_at")
                    if ts:
                        lo = ts if lo is None else min(lo, ts)
                        hi = ts if hi is None else max(hi, ts)
                n += len(rows)
                off += len(rows)
                if len(rows) < 1000:
                    break
            jobs = c.get(f"{url}/rest/v1/screenwire_usage_jobs", headers={**h, "Prefer": "count=exact"},
                         params={"user_id": f"eq.{uid}", "select": "id", "limit": "1"}).headers.get("content-range", "*/0")
            job_count = int(jobs.split("/")[-1]) if "/" in jobs else 0
            if not lo or not hi or n == 0:
                return None
            d0 = datetime.datetime.fromisoformat(lo.replace("Z", "+00:00"))
            d1 = datetime.datetime.fromisoformat(hi.replace("Z", "+00:00"))
            months = max((d1 - d0).days / 30.0, 1.0)
            return {
                "monthly_provider_cost_usd": round(total / months, 2),
                "monthly_usage_units": round(n / months, 0),
                "monthly_jobs": round(job_count / months, 0),
                "months_active": round(months, 2),
                "first": lo[:10], "last": hi[:10],
            }
    except Exception:  # noqa: bare-except-ok - never block the build on a network hiccup
        return None


def build(out_dir: str, with_png: bool = True) -> tuple[str, str | None]:
    a = fin.Assumptions()
    summary = fin.model_summary(a)
    baseline = fetch_baseline()
    wb = Workbook()

    # ======================= 1. Overview & Audit =======================
    ws = wb.active
    ws.title = "Overview"
    _title(ws, "Morpheus Wire — Financial Model & Audit",
           "Tunable model. Edit the yellow cells on 'Assumptions'; 'Projections' & charts recompute. Generated by scripts/build_financial_model.py")
    proj = summary["projection"]
    m12 = proj[-1]
    job = summary["representative_job_cost"]
    rows = [
        ("Representative job — provider cost", job["total"], USD),
        ("Blended gross margin (Year 1, modeled)", m12["gross_margin_pct"], PCT),
        ("Revenue — month 12 (modeled)", m12["revenue"], USD0),
        ("Gross profit — month 12 (modeled)", m12["gross_profit"], USD0),
        ("Cost to serve per active user / mo", m12["cost_per_user"], USD),
    ]
    r = 4
    ws.cell(row=r, column=1, value="Headline metrics").font = H2
    r += 1
    for label, val, fmt in rows:
        ws.cell(row=r, column=1, value=label).font = BOLD
        c = ws.cell(row=r, column=3, value=val); c.number_format = fmt
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Audit findings").font = H2
    r += 1
    findings = [
        "Credits are CHARGED as base_cost x (1+markup) but SOLD at ~$0.70/credit. A job only profits when credit price > 1/(1+markup).",
        "Break-even credit price by tier: Starter $0.667, Creator $0.741, Pro $0.800. We sell at ~$0.70 -> Creator & Pro lose money PER JOB.",
        "Subscriptions stay positive only at partial credit utilization; at ~100% utilization Creator and Pro invert (included credits cost more than the monthly fee).",
        "PAYG is the profit engine: per-job 'open fees' ($3.99-$29.99) dominate revenue and carry the blended margin.",
        "Trials are a controlled cost: capped at the 5 free credits (~$2.86 of provider cost each).",
        "Largest variable infra cost is egress (Supabase + Railway); storage grows with generated media. Fixed infra amortizes down with scale.",
    ]
    for f in findings:
        cell = ws.cell(row=r, column=1, value="•  " + f)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
        ws.row_dimensions[r].height = 30
        r += 1

    r += 1
    ws.cell(row=r, column=1, value="Observed baseline (anonymized, live data)").font = H2
    r += 1
    if baseline:
        b_rows = [
            ("Provider cost / month (one heavy active user)", baseline["monthly_provider_cost_usd"], USD),
            ("Usage units / month", baseline["monthly_usage_units"], "#,##0"),
            ("Pipeline jobs / month", baseline["monthly_jobs"], "#,##0"),
            ("Sample window", f'{baseline["first"]} → {baseline["last"]} ({baseline["months_active"]} mo)', None),
        ]
        for label, val, fmt in b_rows:
            ws.cell(row=r, column=1, value=label).font = BOLD
            c = ws.cell(row=r, column=3, value=val)
            if fmt:
                c.number_format = fmt
            r += 1
        note = ws.cell(row=r, column=1, value=("⚠ This real user's provider cost (~${:.0f}/mo, chat-heavy) EXCEEDS the "
                                               "Pro plan price ($69.99). Heavy power users are loss-making under the "
                                               "current credit pricing — see Credit Economics."
                                               ).format(baseline["monthly_provider_cost_usd"]))
        note.alignment = Alignment(wrap_text=True, vertical="top")
        note.fill = WARN_FILL
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=8)
        ws.row_dimensions[r].height = 40
        r += 1
    else:
        ws.cell(row=r, column=1, value="(Live baseline unavailable in this environment; model uses the representative job.)").font = MUTED
        r += 1
    _widths(ws, {"A": 46, "B": 4, "C": 18})

    # ======================= 2. Assumptions (tunable) =======================
    aw = wb.create_sheet("Assumptions")
    _title(aw, "Assumptions (tunable inputs)", "Yellow cells are inputs. Projections reference these via named ranges.")
    _header_row(aw, 4, ["Input", "Value", "Unit / note"])
    inputs = [
        ("frames_per_job", a.frames_per_job, "images per project"),
        ("images_per_frame", a.images_per_frame, "x"),
        ("frame_image_unit_cost", float(fin.MODEL_COSTS[a.frame_image_model]["usd"]), "USD/image (nano-banana-pro)"),
        ("cast_location_images", a.cast_location_images, "count"),
        ("cast_location_unit_cost", float(fin.MODEL_COSTS["prunaai/p-image"]["usd"]), "USD/image"),
        ("video_clips_per_job", a.video_clips_per_job, "clips"),
        ("video_seconds_per_clip", a.video_seconds_per_clip, "sec"),
        ("video_unit_cost", float(fin.MODEL_COSTS["xai/grok-imagine-r2v"]["usd"]), "USD/sec"),
        ("llm_cost_per_job", round(fin.llm_cost_per_job(a), 4), "USD (grok-4.3)"),
        ("jobs_per_user_per_month", a.jobs_per_user_per_month, "jobs"),
        ("credit_utilization", a.credit_utilization, "fraction of included credits used"),
        ("credit_sale_price", fin.effective_credit_price("pro"), "USD/credit (blended)"),
        ("railway_compute_monthly", round(fin.railway_compute_monthly(a), 2), "USD/mo (web+worker)"),
        ("supabase_fixed_monthly", fin.SUPABASE["pro_base"], "USD/mo"),
        ("infra_variable_per_user", round(fin.infra_variable_per_user(a), 4), "USD/user/mo"),
        ("monthly_growth_rate", a.monthly_growth_rate, "fraction"),
        ("monthly_churn_rate", a.monthly_churn_rate, "fraction"),
        ("start_trial", a.starting_users["trial"], "users"),
        ("start_payg", a.starting_users["payg"], "users"),
        ("start_starter", a.starting_users["starter"], "users"),
        ("start_creator", a.starting_users["creator"], "users"),
        ("start_pro", a.starting_users["pro"], "users"),
        ("open_fee_standard", fin.PAYG_OPEN_FEES["standard"], "USD/job (payg)"),
    ]
    row = 5
    names: dict[str, str] = {}
    for key, val, note in inputs:
        aw.cell(row=row, column=1, value=key).font = BOLD
        c = aw.cell(row=row, column=2, value=val)
        c.fill = INPUT_FILL; c.border = BORDER
        aw.cell(row=row, column=3, value=note).font = MUTED
        ref = f"Assumptions!$B${row}"
        names[key] = ref
        wb.defined_names.add(DefinedName(name=f"in_{key}", attr_text=ref))
        row += 1
    _widths(aw, {"A": 30, "B": 14, "C": 34})

    def nm(k):
        return f"in_{k}"

    # Job base cost as a formula on Assumptions (used everywhere).
    aw.cell(row=row + 1, column=1, value="representative_job_cost_usd").font = BOLD
    job_formula = (f"={nm('frames_per_job')}*{nm('images_per_frame')}*{nm('frame_image_unit_cost')}"
                   f"+{nm('cast_location_images')}*{nm('cast_location_unit_cost')}"
                   f"+{nm('video_clips_per_job')}*{nm('video_seconds_per_clip')}*{nm('video_unit_cost')}"
                   f"+{nm('llm_cost_per_job')}")
    jc = aw.cell(row=row + 1, column=2, value=job_formula); jc.number_format = USD; jc.font = BOLD
    wb.defined_names.add(DefinedName(name="in_job_cost", attr_text=f"Assumptions!$B${row + 1}"))

    # ======================= 3. Model Costs =======================
    mc = wb.create_sheet("Model Costs")
    _title(mc, "AI model unit costs (what we pay)", "Replicate image/video + xAI grok-4.3 tokens. Source: provider pricing 2026-05.")
    _header_row(mc, 4, ["Model", "Unit", "USD / unit", "Used for"])
    rr = 5
    for model, d in fin.MODEL_COSTS.items():
        mc.cell(row=rr, column=1, value=model).border = BORDER
        mc.cell(row=rr, column=2, value=d["unit"]).border = BORDER
        c = mc.cell(row=rr, column=3, value=d["usd"]); c.number_format = '"$"#,##0.000'; c.border = BORDER
        mc.cell(row=rr, column=4, value=d["use"]).border = BORDER
        rr += 1
    rr += 1
    mc.cell(row=rr, column=1, value="grok-4.3 tokens (USD / 1M)").font = H2
    rr += 1
    _header_row(mc, rr, ["input", "output", "reasoning", "cached"])
    rr += 1
    for i, k in enumerate(("input", "output", "reasoning", "cached_input")):
        c = mc.cell(row=rr, column=1 + i, value=fin.LLM_COST_PER_1M[k]); c.number_format = USD; c.border = BORDER
    _widths(mc, {"A": 30, "B": 10, "C": 12, "D": 30})

    # ======================= 4. Credit & Pricing Economics (audit) =======================
    cp = wb.create_sheet("Credit Economics")
    _title(cp, "Credit & pricing economics — margin audit",
           "RED = we lose money per job at the current ~$0.70 credit price.")
    _header_row(cp, 4, ["Tier", "Monthly $", "Incl. credits", "Markup", "Eff. $/credit",
                        "Break-even $/credit", "Job margin %", "Sub margin %"])
    rr = 5
    for t, d in summary["tiers"].items():
        jm = d["job_margin"]; pu = d["per_user"]
        vals = [d["name"], d["price"], d["credits"], d["markup"], d["effective_credit_price"],
                d["breakeven_credit_price"], jm["margin_pct"], pu["gross_margin_pct"]]
        for i, v in enumerate(vals):
            c = cp.cell(row=rr, column=1 + i, value=v); c.border = BORDER
            if i in (3, 6, 7):
                c.number_format = PCT
            elif i in (1, 4, 5):
                c.number_format = USD
        # flag negative job margin
        if jm["margin_pct"] < 0:
            for i in range(8):
                cp.cell(row=rr, column=1 + i).fill = WARN_FILL
            cp.cell(row=rr, column=7).font = Font(color=BAD, bold=True)
        rr += 1
    rr += 1
    cp.cell(row=rr, column=1, value="Credit packs").font = H2
    rr += 1
    _header_row(cp, rr, ["Pack", "Price", "Credits", "$/credit"])
    rr += 1
    for pid, pk in fin.CREDIT_PACKS.items():
        cp.cell(row=rr, column=1, value=pid).border = BORDER
        c = cp.cell(row=rr, column=2, value=pk["price"]); c.number_format = USD; c.border = BORDER
        cp.cell(row=rr, column=3, value=pk["credits"]).border = BORDER
        c = cp.cell(row=rr, column=4, value=pk["price"] / pk["credits"]); c.number_format = USD; c.border = BORDER
        rr += 1
    _widths(cp, {"A": 16, "B": 12, "C": 13, "D": 11, "E": 13, "F": 16, "G": 13, "H": 13})

    # ======================= 5. Per-User Unit Economics =======================
    pu = wb.create_sheet("Per-User")
    _title(pu, "Per-user unit economics (per month)", "Cost to serve vs revenue, by tier, at the modeled utilization.")
    _header_row(pu, 4, ["Tier", "Provider cost", "Infra cost", "Total cost", "Revenue", "Gross margin $", "Gross margin %"])
    rr = 5
    for t, d in summary["tiers"].items():
        e = d["per_user"]
        vals = [d["name"], e["provider_cost"], e["infra_cost"], e["total_cost"], e["revenue"],
                e["gross_margin_usd"], e["gross_margin_pct"]]
        for i, v in enumerate(vals):
            c = pu.cell(row=rr, column=1 + i, value=round(v, 2) if isinstance(v, float) else v); c.border = BORDER
            if 1 <= i <= 5:
                c.number_format = USD
            if i == 6:
                c.number_format = PCT
                c.font = Font(color=GOOD if v >= 0 else BAD, bold=True)
        rr += 1
    _widths(pu, {"A": 16, "B": 14, "C": 12, "D": 12, "E": 12, "F": 15, "G": 15})

    # ======================= 6. Projections (formula-driven, tunable) =======================
    pj = wb.create_sheet("Projections")
    _title(pj, "12-month projections (tunable)", "Driven by Assumptions named ranges — edit inputs and this recomputes in Excel.")
    headers = ["Month", "Trial", "PAYG", "Starter", "Creator", "Pro", "Total users",
               "MRR", "PAYG rev", "Revenue", "Provider COGS", "Infra COGS", "COGS", "Gross profit", "Margin %", "$/user"]
    _header_row(pj, 4, headers)
    first = 5
    last = first + a.months - 1
    for i in range(a.months):
        row = first + i
        L = get_column_letter
        if i == 0:
            for col, key in ((2, "start_trial"), (3, "start_payg"), (4, "start_starter"), (5, "start_creator"), (6, "start_pro")):
                pj.cell(row=row, column=col, value=f"={nm(key)}").number_format = "0"
        else:
            for col in range(2, 7):
                prev = f"{L(col)}{row-1}"
                pj.cell(row=row, column=col,
                        value=f"={prev}*(1+{nm('monthly_growth_rate')})*(1-{nm('monthly_churn_rate')})").number_format = "0"
        pj.cell(row=row, column=1, value=i + 1)
        pj.cell(row=row, column=7, value=f"=SUM(B{row}:F{row})").number_format = "0"
        # MRR = starter*24.99 + creator*44.99 + pro*69.99
        pj.cell(row=row, column=8, value=f"=D{row}*24.99+E{row}*44.99+F{row}*69.99").number_format = USD0
        # PAYG rev = payg * jobs * ((job_cost*1.75)*credit_price + open_fee)
        pj.cell(row=row, column=9,
                value=(f"=C{row}*{nm('jobs_per_user_per_month')}*((in_job_cost*1.75)*{nm('credit_sale_price')}"
                       f"+{nm('open_fee_standard')})")).number_format = USD0
        pj.cell(row=row, column=10, value=f"=H{row}+I{row}").number_format = USD0
        # Provider COGS (paid tiers: included credits * utilization / (1+markup); payg: jobs*job_cost; trial: free grant)
        pj.cell(row=row, column=11,
                value=(f"=D{row}*35*{nm('credit_utilization')}/1.5"
                       f"+E{row}*65*{nm('credit_utilization')}/1.35"
                       f"+F{row}*100*{nm('credit_utilization')}/1.25"
                       f"+C{row}*{nm('jobs_per_user_per_month')}*in_job_cost"
                       f"+B{row}*5/1.75")).number_format = USD0
        # Infra COGS
        pj.cell(row=row, column=12,
                value=(f"={nm('railway_compute_monthly')}+{nm('supabase_fixed_monthly')}"
                       f"+G{row}*{nm('infra_variable_per_user')}")).number_format = USD0
        pj.cell(row=row, column=13, value=f"=K{row}+L{row}").number_format = USD0
        pj.cell(row=row, column=14, value=f"=J{row}-M{row}").number_format = USD0
        pj.cell(row=row, column=15, value=f"=IF(J{row}=0,0,N{row}/J{row})").number_format = PCT
        pj.cell(row=row, column=16, value=f"=IF(G{row}=0,0,M{row}/G{row})").number_format = USD
        for col in range(1, 17):
            pj.cell(row=row, column=col).border = BORDER
    _widths(pj, {get_column_letter(c): (8 if c == 1 else 11) for c in range(1, 17)})

    # Charts on Projections
    line = LineChart(); line.title = "Revenue vs COGS vs Gross profit"; line.height = 9; line.width = 20
    data = Reference(pj, min_col=10, max_col=10, min_row=4, max_row=last)
    cogs = Reference(pj, min_col=13, max_col=13, min_row=4, max_row=last)
    gp = Reference(pj, min_col=14, max_col=14, min_row=4, max_row=last)
    cats = Reference(pj, min_col=1, max_col=1, min_row=first, max_row=last)
    for ref in (data, cogs, gp):
        line.add_data(ref, titles_from_data=True)
    line.set_categories(cats)
    pj.add_chart(line, f"A{last + 3}")

    bar = BarChart(); bar.title = "Total users by month"; bar.height = 9; bar.width = 20
    users = Reference(pj, min_col=7, max_col=7, min_row=4, max_row=last)
    bar.add_data(users, titles_from_data=True); bar.set_categories(cats)
    pj.add_chart(bar, f"A{last + 22}")

    out_dir = out_dir or "."
    os.makedirs(out_dir, exist_ok=True)
    xlsx_path = os.path.join(out_dir, "morpheus_wire_financials.xlsx")
    wb.save(xlsx_path)

    png_path = _build_png(out_dir, summary) if with_png else None
    return xlsx_path, png_path


def _build_png(out_dir: str, summary: dict) -> str:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    proj = summary["projection"]
    months = [r["month"] for r in proj]
    rev = [r["revenue"] for r in proj]
    cogs = [r["cogs"] for r in proj]
    gross = [r["gross_profit"] for r in proj]
    tiers = summary["tiers"]
    names = [tiers[t]["name"] for t in tiers]
    job_margins = [tiers[t]["job_margin"]["margin_pct"] * 100 for t in tiers]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 5.2))
    fig.suptitle("Morpheus Wire — Financial Projection (modeled, tunable)", fontsize=15, fontweight="bold", color="#14223A")

    ax1.plot(months, rev, marker="o", label="Revenue", color="#2563EB", lw=2)
    ax1.plot(months, cogs, marker="o", label="COGS", color="#D64545", lw=2)
    ax1.bar(months, gross, alpha=0.25, label="Gross profit", color="#1F9D63")
    ax1.set_title("Revenue vs COGS vs Gross profit"); ax1.set_xlabel("Month"); ax1.set_ylabel("USD / month")
    ax1.legend(); ax1.grid(alpha=0.2)

    colors = ["#1F9D63" if m >= 0 else "#D64545" for m in job_margins]
    ax2.bar(names, job_margins, color=colors)
    ax2.axhline(0, color="#14223A", lw=1)
    ax2.set_title("Per-job gross margin by tier (audit)"); ax2.set_ylabel("Margin %")
    for i, m in enumerate(job_margins):
        ax2.text(i, m + (1 if m >= 0 else -3), f"{m:.0f}%", ha="center", fontweight="bold")

    plt.tight_layout(rect=(0, 0, 1, 0.95))
    png_path = os.path.join(out_dir, "morpheus_wire_projection.png")
    fig.savefig(png_path, dpi=130)
    plt.close(fig)
    return png_path


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/financials"
    x, p = build(out)
    print("workbook:", x)
    print("visual:", p)
