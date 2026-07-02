"""Mechanical frame report (PDF) for test-38 / DeepSeek.

Per beat: directional previs (grounding, Stage 2/5) -> generated frame (Stage 5),
with the edit-mode frame prompt mapped beneath. Letter page, images fit to width.
"""
import glob
import html
import json
import os
import re

from PIL import Image as PImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (Image, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

PROJ = r"C:\Users\Nikoles\.morpheuswire-local-data\projects\test38_ds_run3"
BLOCKING = os.path.join(PROJ, "frames", "blocking")
COMPOSED = os.path.join(PROJ, "frames", "composed")
PROMPTS = os.path.join(PROJ, "frames", "prompts")
OUT = os.path.join(PROJ, "reports", "Test38_DeepSeek_mechanical_report.pdf")

os.makedirs(os.path.dirname(OUT), exist_ok=True)
styles = getSampleStyleSheet()
H = ParagraphStyle("H", parent=styles["Heading2"], fontSize=13, spaceAfter=2, textColor=colors.HexColor("#1b2330"))
CAP = ParagraphStyle("CAP", parent=styles["Normal"], fontSize=8.5, textColor=colors.HexColor("#3a4658"), spaceAfter=4)
LBL = ParagraphStyle("LBL", parent=styles["Normal"], fontSize=7.5, textColor=colors.grey)
BODY = ParagraphStyle("BODY", parent=styles["Normal"], fontSize=6.6, leading=8.4, textColor=colors.HexColor("#222"))
IMG_W = 3.5 * inch


def shot_caption(prompt: str) -> str:
    m = re.search(r"DRIVING SHOT DESCRIPTION:\s*(.+?)(?:\n\n|\Z)", prompt, re.S)
    if not m:
        return ""
    return " ".join(m.group(1).split())[:240]


THUMB_DIR = os.path.join(PROJ, "reports", "_pdf_thumbs")
os.makedirs(THUMB_DIR, exist_ok=True)


def scaled(path: str, w: float, key: str) -> Image:
    im = PImage.open(path).convert("RGB")
    tw = 660  # downscale to a thumbnail so the PDF stays small (~MBs, not GBs)
    if im.width > tw:
        im = im.resize((tw, max(1, int(im.height * tw / im.width))))
    tp = os.path.join(THUMB_DIR, key + ".jpg")
    im.save(tp, "JPEG", quality=80)
    return Image(tp, width=w, height=w * im.height / im.width)


def main() -> None:
    doc = SimpleDocTemplate(OUT, pagesize=letter, topMargin=0.5 * inch,
                            bottomMargin=0.5 * inch, leftMargin=0.5 * inch, rightMargin=0.5 * inch)
    story = [
        Paragraph("Morpheus Wire — Test 38", styles["Title"]),
        Paragraph("DeepSeek v4-flash · Mechanical Frame Report", CAP),
        Paragraph("Per beat: directional previs (Stage 2/5 grounding — the img2img input, with "
                  "FRONT/BACK plates, gaze cone, nose, front-lit shading) → generated frame "
                  "(Stage 5, nano-banana-2 edit), with the edit-mode frame prompt mapped beneath.", LBL),
        PageBreak(),
    ]
    cams = sorted(glob.glob(os.path.join(BLOCKING, "f_*_cam.png")))
    n = 0
    for cam in cams:
        fid = os.path.basename(cam).replace("_cam.png", "")
        gen = os.path.join(COMPOSED, fid + "_gen.png")
        if not (os.path.exists(gen) and os.path.getsize(gen) > 50000):
            continue
        prompt = ""
        pj = os.path.join(PROMPTS, fid + "_prompt.json")
        if os.path.exists(pj):
            prompt = str(json.load(open(pj, encoding="utf-8")).get("prompt") or "")
        story.append(Paragraph(fid, H))
        cap = shot_caption(prompt)
        if cap:
            story.append(Paragraph(cap, CAP))
        tbl = Table(
            [[Paragraph("Stage 2/5 — directional previs (grounding / img2img input)", LBL),
              Paragraph("Stage 5 — generated frame", LBL)],
             [scaled(cam, IMG_W, fid + "_prev"), scaled(gen, IMG_W, fid + "_gen")]],
            colWidths=[IMG_W + 8, IMG_W + 8])
        tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("BOTTOMPADDING", (0, 0), (-1, 0), 2)]))
        story.append(tbl)
        story.append(Spacer(1, 5))
        story.append(Paragraph("Frame prompt (edit-mode, truncated):", LBL))
        ptxt = html.escape(prompt[:2000]).replace("\n", "<br/>")
        story.append(Paragraph(ptxt or "(no prompt)", BODY))
        story.append(PageBreak())
        n += 1
    doc.build(story)
    print(f"wrote {OUT} ({n} frames)")


if __name__ == "__main__":
    main()
