#!/usr/bin/env python3
"""nano-banana-2 reference-conditioning lab.

Goal: find the configuration that (a) keeps the environment locked to the
location/previous refs and (b) lets the prompt freely choose a NEW camera
angle (no composition copying from the previous frame).

Every run logs mechanically to runs.jsonl: arm, repeat, full prompt, ref
manifest (role, file, sha256), prediction id, latency, output sha, and
post-hoc similarity metrics vs the previous-frame ref (composition copying)
and the location ref.
"""
import base64, hashlib, json, math, os, sys, time, urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageFilter

LAB = Path("/tmp/nb2lab")
OUT = LAB / "out"
REFS = LAB / "refs"
LAB.mkdir(parents=True, exist_ok=True)
OUT.mkdir(exist_ok=True)
REFS.mkdir(exist_ok=True)
LOG = LAB / "runs.jsonl"
TOKEN = os.environ.get("REPLICATE_API_TOKEN", "")
MODEL = "google/nano-banana-2"

# The shot we ask every arm to produce: a NEW angle (low, from the lane)
# on the same world as the previous frame (balcony-level two-shot).
GOAL_PROMPT = (
    "Cinematic film still, late Ming dynasty Nanjing canal town at dusk. "
    "LOW-ANGLE shot from the stone lane beside the canal, camera near the "
    "ground looking steeply UP at the third-floor balcony of the pavilion, "
    "where the young courtesan (pale green robe) leans on the carved peony "
    "lattice railing gazing down. In the lower foreground right, the young "
    "florist (grey hair-tie, plain robe) stands at his open wooden shutter "
    "counter with potted orchids. Red lanterns, warm window light, wet "
    "flagstones. Photorealistic, anamorphic, 35mm."
)

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()[:12]

def data_uri(p):
    b = Path(p).read_bytes()
    return "data:image/jpeg;base64," + base64.b64encode(b).decode()

def font(sz):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",):
        try: return ImageFont.truetype(f, sz)
        except Exception: pass
    return ImageFont.load_default()

def label_image(src, dst, text, bar_h=64):
    im = Image.open(src).convert("RGB")
    w, h = im.size
    out = Image.new("RGB", (w, h + bar_h), (12, 12, 12))
    out.paste(im, (0, bar_h))
    d = ImageDraw.Draw(out)
    d.rectangle([0, 0, w, bar_h], fill=(12, 12, 12))
    d.text((12, bar_h // 2), text, fill=(255, 230, 90), font=font(int(bar_h*0.45)), anchor="lm")
    out.save(dst, quality=90); return dst

def stitch(cells, dst, cell_w=680):
    """cells: list of (path, caption). Grid 2 cols."""
    tiles = []
    for p, cap in cells:
        im = Image.open(p).convert("RGB")
        r = cell_w / im.width
        im = im.resize((cell_w, int(im.height * r)))
        bar = 56
        t = Image.new("RGB", (cell_w, im.height + bar), (12,12,12))
        t.paste(im, (0, bar))
        ImageDraw.Draw(t).text((10, bar//2), cap, fill=(255,230,90), font=font(26), anchor="lm")
        tiles.append(t)
    cols = 2
    rows = math.ceil(len(tiles) / cols)
    row_h = [max(t.height for t in tiles[r*cols:(r+1)*cols]) for r in range(rows)]
    W, H = cols*cell_w, sum(row_h)
    sheet = Image.new("RGB", (W, H), (12,12,12))
    y = 0
    for r in range(rows):
        for c, t in enumerate(tiles[r*cols:(r+1)*cols]):
            sheet.paste(t, (c*cell_w, y))
        y += row_h[r]
    sheet.save(dst, quality=88); return dst

def predict(prompt, image_paths, tag):
    body = {"input": {"prompt": prompt, "aspect_ratio": "16:9",
                      "resolution": "2K", "output_format": "png",
                      "image_input": [data_uri(p) for p in image_paths]}}
    req = urllib.request.Request(
        f"https://api.replicate.com/v1/models/{MODEL}/predictions",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json",
                 "Prefer": "wait=60"}, method="POST")
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=120) as r:
        pred = json.loads(r.read())
    # poll if not finished
    while pred.get("status") in ("starting", "processing"):
        time.sleep(3)
        q = urllib.request.Request(f"https://api.replicate.com/v1/predictions/{pred['id']}",
                                   headers={"Authorization": f"Bearer {TOKEN}"})
        with urllib.request.urlopen(q, timeout=60) as r:
            pred = json.loads(r.read())
    dt = time.time() - t0
    out_path = None
    if pred.get("status") == "succeeded":
        url = pred["output"] if isinstance(pred["output"], str) else pred["output"][0]
        out_path = OUT / f"{tag}.png"
        urllib.request.urlretrieve(url, out_path)
    return pred, dt, out_path

def small(p, size=(64,36)): return list(Image.open(p).convert("L").resize(size).getdata())
def edges(p, size=(64,36)):
    return list(Image.open(p).convert("L").resize((128,72)).filter(ImageFilter.FIND_EDGES).resize(size).getdata())
def ncc(a,b):
    n=len(a); ma,mb=sum(a)/n,sum(b)/n
    num=sum((x-ma)*(y-mb) for x,y in zip(a,b))
    da=math.sqrt(sum((x-ma)**2 for x in a)) or 1; db=math.sqrt(sum((y-mb)**2 for y in b)) or 1
    return round(num/(da*db),3)

def metrics(out_path):
    if not out_path: return {}
    return {
        "sim_prev_gray": ncc(small(out_path), small(REFS/"f_009_previous.jpg")),
        "sim_prev_edge": ncc(edges(out_path), edges(REFS/"f_009_previous.jpg")),
        "sim_loc_gray": ncc(small(out_path), small(REFS/"f_009_location.jpg")),
        "sim_loc_edge": ncc(edges(out_path), edges(REFS/"f_009_location.jpg")),
    }

def log(rec):
    with open(LOG, "a") as f: f.write(json.dumps(rec) + "\n")
    print(f"[{rec['arm']}#{rec['repeat']}] {rec['status']} {rec.get('latency_s','')}s "
          f"prev={rec.get('sim_prev_gray')}/{rec.get('sim_prev_edge')} "
          f"loc={rec.get('sim_loc_gray')}/{rec.get('sim_loc_edge')}", flush=True)

LOC = REFS/"f_009_location.jpg"; PREV = REFS/"f_009_previous.jpg"
C1 = REFS/"cast_01.jpg"; C2 = REFS/"cast_02.jpg"; DIR = REFS/"f_009_directional.jpg"

def arm_refs(arm):
    W = LAB/"work"; W.mkdir(exist_ok=True)
    if arm == "A_baseline":
        pre = ("Reference protocol (in order):\n"
               "  1. directional blocking guide (camera-POV layout)\n"
               "  2. cast state reference 1\n  3. cast state reference 2\n"
               "  4. location reference (architecture, materials, lighting)\n"
               "  5. previous-frame continuity guide — background continuity only\n\n")
        return [DIR, C1, C2, LOC, PREV], pre + GOAL_PROMPT
    if arm == "B_labeled":
        refs = [
            label_image(C1, W/"b_c1.jpg", "IMAGE 1 · CAST A — identity/wardrobe only"),
            label_image(C2, W/"b_c2.jpg", "IMAGE 2 · CAST B — identity/wardrobe only"),
            label_image(LOC, W/"b_loc.jpg", "IMAGE 3 · LOCATION — match this architecture EXACTLY"),
            label_image(PREV, W/"b_prev.jpg", "IMAGE 4 · PREVIOUS FRAME — environment continuity ONLY. DO NOT copy this camera or layout"),
        ]
        pre = ("Each reference image carries a yellow label naming its role; obey the labels. "
               "Image 3 is the canonical environment. Image 4 shows the same world from the "
               "PREVIOUS shot — keep its world consistent but you MUST choose the new camera "
               "angle described in the text, not the angle of Image 4.\n\n")
        return refs, pre + GOAL_PROMPT
    if arm == "C_stitched":
        sheet = stitch([
            (C1, "CAST A - identity only"), (C2, "CAST B - identity only"),
            (LOC, "LOCATION - match architecture EXACTLY"),
            (PREV, "PREVIOUS SHOT - world continuity only, NOT camera"),
        ], W/"c_sheet.jpg")
        pre = ("The single reference image is a labeled contact sheet: top row = the two cast "
               "identities, bottom-left = the canonical location, bottom-right = the previous "
               "shot for world continuity. Compose a NEW shot per the text; never reproduce "
               "the sheet layout or any caption text in the output.\n\n")
        return [sheet], pre + GOAL_PROMPT
    if arm == "D_text_camera":
        refs = [C1, C2, LOC,
                label_image(PREV, W/"d_prev.jpg", "PREVIOUS FRAME — world continuity ONLY — change the camera")]
        pre = ("Image 1 and Image 2 are the cast identities. Image 3 is the canonical location: "
               "reproduce its architecture, materials and lighting exactly. Image 4 (labeled) is "
               "the previous shot: keep the same world, but the camera MUST move — the new shot "
               "is a completely different angle as described.\n\n")
        return refs, pre + GOAL_PROMPT
    if arm == "E_no_previous":
        pre = ("Image 1 and Image 2 are the cast identities. Image 3 is the canonical location: "
               "reproduce its architecture, materials and lighting exactly.\n\n")
        return [C1, C2, LOC], pre + GOAL_PROMPT
    raise ValueError(arm)

KEEP_PROMPT = (
    "SAME SHOT as the previous frame: keep the exact same camera position, focal "
    "length, framing, balcony, railing carving, lanterns, buildings, canal, and "
    "lighting. Change ONLY this: the courtesan on the balcony lifts one hand in a "
    "small hesitant wave, and the florist below looks up toward her. Cinematic "
    "film still, photorealistic."
)

def arm_refs_keep(arm):
    W = LAB/"work"; W.mkdir(exist_ok=True)
    if arm == "K_edit_only":
        return [PREV], KEEP_PROMPT
    if arm == "K_keep_labeled":
        refs = [
            label_image(PREV, W/"k_prev.jpg", "IMAGE 1 · PREVIOUS FRAME — KEEP this exact camera, framing and environment"),
            label_image(C1, W/"k_c1.jpg", "IMAGE 2 · CAST A — identity only"),
            label_image(C2, W/"k_c2.jpg", "IMAGE 3 · CAST B — identity only"),
        ]
        return refs, ("Image 1 is the previous frame: reproduce its camera, framing and "
                      "environment EXACTLY. Images 2-3 pin the cast identities.\n\n" + KEEP_PROMPT)
    raise ValueError(arm)


if __name__ == "__main__":
    if not TOKEN:
        sys.exit("REPLICATE_API_TOKEN is not set")
    arms = sys.argv[1].split(",") if len(sys.argv) > 1 else ["A_baseline","B_labeled","C_stitched","D_text_camera","E_no_previous"]
    repeats = int(sys.argv[2]) if len(sys.argv) > 2 else 2
    for arm in arms:
        for rep in range(1, repeats+1):
            refs, prompt = arm_refs_keep(arm) if arm.startswith("K_") else arm_refs(arm)
            tag = f"{arm}_r{rep}"
            try:
                pred, dt, out_path = predict(prompt, refs, tag)
                rec = {"arm": arm, "repeat": rep, "status": pred.get("status"),
                       "prediction_id": pred.get("id"), "latency_s": round(dt,1),
                       "error": pred.get("error"),
                       "refs": [{"file": str(p), "sha": sha(p)} for p in refs],
                       "prompt": prompt, "output": str(out_path) if out_path else None,
                       "output_sha": sha(out_path) if out_path else None}
                rec.update(metrics(out_path))
            except Exception as exc:
                rec = {"arm": arm, "repeat": rep, "status": "exception", "error": str(exc)}
            log(rec)
