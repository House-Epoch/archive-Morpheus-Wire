"""Build side-by-side contact sheets: previs/grounding | generated frame.

For the test-38 frame-gen alignment review. Pairs each frame's directional
blocking cam render (the img2img input) with its composed output, tiles N per
sheet, and writes them to a tmp dir for visual comparison.
"""
import glob
import os

from PIL import Image, ImageDraw, ImageFont

PROJ = r"C:\Users\Nikoles\.morpheuswire-local-data\projects\test38_ds_run3"
BLOCKING = os.path.join(PROJ, "frames", "blocking")
COMPOSED = os.path.join(PROJ, "frames", "composed")
OUT_DIR = r"C:\Users\Nikoles\.morpheuswire-local-data\tmp\compare"
H = 300          # per-image row height
PAD = 10
LBL = 18
PER_SHEET = 8

os.makedirs(OUT_DIR, exist_ok=True)
try:
    FONT = ImageFont.truetype("arial.ttf", 14)
except Exception:
    FONT = ImageFont.load_default()


def _resized(path: str, h: int) -> Image.Image:
    im = Image.open(path).convert("RGB")
    w = max(1, int(im.width * h / im.height))
    return im.resize((w, h))


def main() -> None:
    pairs = []
    for cam in sorted(glob.glob(os.path.join(BLOCKING, "f_*_cam.png"))):
        fid = os.path.basename(cam).replace("_cam.png", "")
        gen = os.path.join(COMPOSED, fid + "_gen.png")
        if os.path.exists(gen) and os.path.getsize(gen) > 50000:
            pairs.append((fid, cam, gen))

    sheet_idx = 0
    for i in range(0, len(pairs), PER_SHEET):
        chunk = pairs[i:i + PER_SHEET]
        rows = [(fid, _resized(cam, H), _resized(gen, H)) for fid, cam, gen in chunk]
        row_w = max(g.width + f.width + 3 * PAD for _, g, f in rows)
        sheet_h = sum(H + LBL + PAD for _ in rows) + PAD
        sheet = Image.new("RGB", (row_w, sheet_h), (18, 20, 26))
        draw = ImageDraw.Draw(sheet)
        y = PAD
        for fid, g, f in rows:
            draw.text((PAD, y), f"{fid}    [ grounding/previs  |  generated frame ]",
                      fill=(225, 225, 235), font=FONT)
            y += LBL
            sheet.paste(g, (PAD, y))
            sheet.paste(f, (g.width + 2 * PAD, y))
            y += H + PAD
        out = os.path.join(OUT_DIR, f"compare_{sheet_idx:02d}.png")
        sheet.save(out)
        print(f"wrote {out} ({len(chunk)} pairs)")
        sheet_idx += 1

    print(f"DONE sheets={sheet_idx} pairs={len(pairs)}")


if __name__ == "__main__":
    main()
