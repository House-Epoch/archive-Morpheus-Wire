"""
Export service for Project Greenlight.

Downloads generated assets from Supabase Storage and packages them
into the requested format: webp, png_zip, jpeg_zip, pdf, mp4.
"""

import asyncio
import io
import logging
import uuid
import zipfile
from datetime import datetime
from typing import Optional

from greenlight.core.dal import DAL
from greenlight.core.storage_service import StorageService

logger = logging.getLogger(__name__)

EXPORT_FORMATS = {"webp", "png_zip", "jpeg_zip", "pdf", "mp4", "mp4_zip"}

# Resolution → base pixel height (or width for portrait)
_RESOLUTION_BASE = {"480p": 480, "720p": 720, "1080p": 1080, "4k": 2160}
# Quality → H.264 CRF value
_QUALITY_CRF = {"low": 28, "medium": 23, "high": 18}
# Aspect ratio string → (w, h) ratio tuple
_ASPECT_RATIO = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5)}


def _resolve_output_dims(resolution: str, aspect_ratio: str) -> tuple[int, int]:
    """Compute even (width, height) from resolution label and aspect ratio string."""
    base = _RESOLUTION_BASE.get(resolution, 1080)
    ar_w, ar_h = _ASPECT_RATIO.get(aspect_ratio, (16, 9))
    if ar_w >= ar_h:
        # Landscape or square: height = base
        height = base
        width = round(height * ar_w / ar_h)
    else:
        # Portrait: width = base
        width = base
        height = round(width * ar_h / ar_w)
    # H.264 requires even dimensions
    width += width % 2
    height += height % 2
    return width, height


def _vf_scale_pad(width: int, height: int) -> str:
    """Build an ffmpeg -vf chain that scales source to target W×H with letterboxing."""
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )


async def create_export(
    project_id: str,
    run_id: str,
    format: str,
    dal: DAL,
    storage: StorageService,
    resolution: str = "1080p",
    quality: str = "medium",
    aspect_ratio: str = "16:9",
) -> dict:
    """
    Create an export package from staged prompts.

    Downloads all generated frame images and packages them per format.
    Returns dict with export_id, status, and download info.
    """
    if format not in EXPORT_FORMATS:
        return {"success": False, "error": f"Unknown format: {format}"}

    export_id = str(uuid.uuid4())

    # Get staged prompts to find generated images
    row = dal.get_staged_prompts(run_id)
    if not row:
        return {"success": False, "error": "No staged prompts found"}

    package = row.get("package", {})
    prompt_format = row.get("format", "storyboard")

    # Collect all image URLs from the package
    image_entries = _collect_images(package, prompt_format)

    if not image_entries:
        return {"success": False, "error": "No generated images to export"}

    # Resolve storage paths to fresh signed URLs
    image_entries = _resolve_urls(image_entries, storage)

    # Download all images
    logger.info(f"Export {export_id}: downloading {len(image_entries)} images")
    images = await _download_images(image_entries)

    if not images:
        return {"success": False, "error": "Failed to download images"}

    # Package into requested format
    try:
        if format == "png_zip":
            data, content_type, filename = _package_zip(images, "png", project_id)
        elif format == "jpeg_zip":
            data, content_type, filename = _package_zip(images, "jpeg", project_id)
        elif format == "webp":
            data, content_type, filename = _package_webp(images, project_id)
        elif format == "pdf":
            data, content_type, filename = _package_pdf(images, project_id)
        elif format == "mp4":
            data, content_type, filename = await _package_mp4(
                images, project_id, resolution=resolution, quality=quality, aspect_ratio=aspect_ratio
            )
        elif format == "mp4_zip":
            data, content_type, filename = await _package_mp4_zip(
                images, project_id, resolution=resolution, quality=quality, aspect_ratio=aspect_ratio
            )
        else:
            return {"success": False, "error": f"Format {format} not implemented"}
    except Exception as e:
        logger.error(f"Export packaging failed: {e}")
        return {"success": False, "error": str(e)}

    # Upload to storage
    try:
        export_path = f"{project_id}/exports/{export_id}/{filename}"
        storage.upload_image("uploads", project_id, f"exports/{export_id}/{filename}", data, content_type)

        download_url = storage.get_signed_url("uploads", export_path, expires_in=7200)

        return {
            "success": True,
            "export_id": export_id,
            "format": format,
            "filename": filename,
            "size_bytes": len(data),
            "frame_count": len(images),
            "download_url": download_url,
            "created_at": datetime.now().isoformat(),
        }
    except Exception as e:
        logger.error(f"Export upload failed: {e}")
        return {"success": False, "error": f"Upload failed: {e}"}


def _resolve_urls(entries: list[dict], storage: StorageService) -> list[dict]:
    """Resolve storage paths to fresh signed URLs.

    If a URL is a storage path (no http prefix), generate a fresh signed URL
    via the storage service. Legacy signed URLs are passed through as-is.
    Also resolves video_url fields if present.
    """
    resolved = []
    for entry in entries:
        url = entry["url"]
        if not url.startswith("http"):
            try:
                signed = storage.get_signed_url("storyboard", url, expires_in=7200)
                if signed:
                    entry = {**entry, "url": signed}
                else:
                    logger.warning(f"Empty signed URL for path {url}, skipping")
                    continue
            except Exception as e:
                logger.warning(f"Failed to sign storage path {url}: {e}")
                continue
        # Also resolve video_url if present
        video_url = entry.get("video_url")
        if video_url and not video_url.startswith("http"):
            try:
                signed = storage.get_signed_url("storyboard", video_url, expires_in=7200)
                if signed:
                    entry = {**entry, "video_url": signed}
            except Exception as e:
                logger.warning(f"Failed to sign video path {video_url}: {e}")
        resolved.append(entry)
    return resolved


def _collect_images(package: dict, format: str) -> list[dict]:
    """Extract image entries (label + URL) from a staged prompt package."""
    entries = []

    if format == "storyboard":
        for frame in package.get("frames", []):
            url = frame.get("image_url")
            if url:
                entries.append({
                    "label": f"frame_{frame.get('frame_number', len(entries) + 1):03d}",
                    "url": url,
                })

    elif format == "comic":
        for page in package.get("pages", []):
            for panel in page.get("panels", []):
                url = panel.get("image_url")
                if url:
                    pn = page.get("page_number", 1)
                    pln = panel.get("panel_number", 1)
                    entries.append({
                        "label": f"page{pn:02d}_panel{pln:02d}",
                        "url": url,
                    })

    elif format == "video":
        for scene in package.get("scenes", []):
            for frame in scene.get("frames", []):
                url = frame.get("image_url")
                if url:
                    sn = scene.get("scene_number", 1)
                    fn = frame.get("frame_number", len(entries) + 1)
                    entry = {
                        "label": f"scene{sn:02d}_frame{fn:03d}",
                        "url": url,
                    }
                    # Include video URL, duration, and trim offset for video exports
                    video_url = frame.get("video_url")
                    if video_url:
                        entry["video_url"] = video_url
                    duration = frame.get("duration", "4s")
                    entry["duration"] = duration
                    trim_in = frame.get("trim_in", 0)
                    if trim_in:
                        entry["trim_in"] = float(trim_in)
                    entries.append(entry)

    return entries


async def _download_images(entries: list[dict]) -> list[dict]:
    """Download images (and optional videos) from URLs.

    Returns list of {label, data, url, video_data?, duration?}.
    """
    import httpx

    async def download_one(entry: dict) -> Optional[dict]:
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.get(entry["url"])
                resp.raise_for_status()
                result = {
                    "label": entry["label"],
                    "data": resp.content,
                    "url": entry["url"],
                }
                # Carry duration through
                if "duration" in entry:
                    result["duration"] = entry["duration"]
                # Download video if available
                video_url = entry.get("video_url")
                if video_url:
                    try:
                        vresp = await client.get(video_url)
                        vresp.raise_for_status()
                        result["video_data"] = vresp.content
                        result["video_url"] = video_url
                    except Exception as ve:
                        logger.warning(f"Failed to download video for {entry['label']}: {ve}")
                return result
        except Exception as e:
            logger.warning(f"Failed to download {entry['label']}: {e}")
            return None

    results = await asyncio.gather(
        *[download_one(e) for e in entries],
        return_exceptions=True,
    )

    return [r for r in results if isinstance(r, dict)]


def _package_zip(
    images: list[dict], img_format: str, project_id: str
) -> tuple[bytes, str, str]:
    """Package images into a ZIP file."""
    buf = io.BytesIO()
    ext = "jpg" if img_format == "jpeg" else img_format

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for img in images:
            data = img["data"]

            # Convert to target format if needed
            if img_format in ("jpeg", "png"):
                try:
                    from PIL import Image
                    pil_img = Image.open(io.BytesIO(data))
                    if img_format == "jpeg":
                        pil_img = pil_img.convert("RGB")
                    out = io.BytesIO()
                    pil_img.save(out, format=img_format.upper(), quality=95)
                    data = out.getvalue()
                except ImportError:
                    pass  # Use raw data if Pillow not available

            zf.writestr(f"{img['label']}.{ext}", data)

    filename = f"greenlight_{project_id[:8]}_{img_format}.zip"
    return buf.getvalue(), "application/zip", filename


def _package_webp(
    images: list[dict], project_id: str
) -> tuple[bytes, str, str]:
    """Package images as a single animated WebP (or ZIP of WebPs if no Pillow)."""
    try:
        from PIL import Image

        pil_images = []
        for img in images:
            pil_img = Image.open(io.BytesIO(img["data"]))
            pil_images.append(pil_img.convert("RGBA"))

        if len(pil_images) == 1:
            # Single image → static WebP
            buf = io.BytesIO()
            pil_images[0].save(buf, format="WEBP", quality=90)
            filename = f"greenlight_{project_id[:8]}.webp"
            return buf.getvalue(), "image/webp", filename

        # Multiple images → animated WebP
        buf = io.BytesIO()
        pil_images[0].save(
            buf,
            format="WEBP",
            save_all=True,
            append_images=pil_images[1:],
            duration=3000,  # 3s per frame
            loop=0,
            quality=85,
        )
        filename = f"greenlight_{project_id[:8]}_animated.webp"
        return buf.getvalue(), "image/webp", filename

    except ImportError:
        # Fallback: ZIP of raw images
        return _package_zip(images, "png", project_id)


def _package_pdf(
    images: list[dict], project_id: str
) -> tuple[bytes, str, str]:
    """Package images into a PDF document."""
    try:
        from PIL import Image

        pil_images = []
        for img in images:
            pil_img = Image.open(io.BytesIO(img["data"]))
            pil_images.append(pil_img.convert("RGB"))

        if not pil_images:
            raise ValueError("No images to export")

        buf = io.BytesIO()
        pil_images[0].save(
            buf,
            format="PDF",
            save_all=True,
            append_images=pil_images[1:],
            resolution=150,
        )
        filename = f"greenlight_{project_id[:8]}.pdf"
        return buf.getvalue(), "application/pdf", filename

    except ImportError:
        raise RuntimeError("Pillow required for PDF export. Install: pip install Pillow")


def _parse_duration_secs(duration: str) -> float:
    """Parse duration string like '4s' or '3.5s' to float seconds."""
    if not duration:
        return 4.0
    import re
    m = re.match(r"^(\d+(?:\.\d+)?)", str(duration))
    return float(m.group(1)) if m else 4.0


async def _package_mp4(
    images: list[dict],
    project_id: str,
    resolution: str = "1080p",
    quality: str = "medium",
    aspect_ratio: str = "16:9",
) -> tuple[bytes, str, str]:
    """Stitch video clips (trimmed to frame duration) into a single MP4.

    For frames with video_data, trims each clip to the frame's duration.
    For frames without video, creates a still image segment.
    Concatenates all segments into one final MP4 via ffmpeg.
    """
    import subprocess
    import tempfile
    import os

    width, height = _resolve_output_dims(resolution, aspect_ratio)
    crf = _QUALITY_CRF.get(quality, 23)
    vf = _vf_scale_pad(width, height)

    with tempfile.TemporaryDirectory() as tmpdir:
        segment_paths = []
        concat_lines = []

        for i, img in enumerate(images):
            duration = _parse_duration_secs(img.get("duration", "4s"))
            trim_in = float(img.get("trim_in", 0))

            if img.get("video_data"):
                # Write the video clip
                clip_path = os.path.join(tmpdir, f"clip_{i:04d}.mp4")
                with open(clip_path, "wb") as f:
                    f.write(img["video_data"])

                # Trim to frame duration (with start offset if trimmed from left)
                trimmed_path = os.path.join(tmpdir, f"seg_{i:04d}.mp4")
                trim_cmd = [
                    "ffmpeg", "-y",
                ]
                if trim_in > 0:
                    trim_cmd += ["-ss", f"{trim_in:.2f}"]
                trim_cmd += [
                    "-i", clip_path,
                    "-t", str(duration),
                    "-c:v", "libx264", "-profile:v", "main", "-level", "4.0",
                    "-preset", "fast",
                    "-crf", str(crf),
                    "-pix_fmt", "yuv420p",
                    "-vf", vf,
                    "-r", "24",
                    "-an",
                    trimmed_path,
                ]
                proc = await asyncio.to_thread(
                    subprocess.run, trim_cmd,
                    capture_output=True, timeout=60,
                )
                if proc.returncode != 0:
                    logger.warning(f"Trim failed for segment {i}, falling back to still: {proc.stderr[:200]}")
                else:
                    segment_paths.append(trimmed_path)
                    concat_lines.append(f"file '{trimmed_path}'")
                    continue

            # Fallback: still image for this frame's duration
            frame_path = os.path.join(tmpdir, f"still_{i:04d}.png")
            try:
                from PIL import Image
                pil_img = Image.open(io.BytesIO(img["data"]))
                pil_img.save(frame_path)
            except ImportError:
                with open(frame_path, "wb") as f:
                    f.write(img["data"])

            still_seg = os.path.join(tmpdir, f"seg_{i:04d}.mp4")
            still_cmd = [
                "ffmpeg", "-y",
                "-loop", "1", "-i", frame_path,
                "-t", str(duration),
                "-c:v", "libx264", "-profile:v", "main", "-level", "4.0",
                "-preset", "fast",
                "-crf", str(crf),
                "-pix_fmt", "yuv420p",
                "-vf", vf,
                "-r", "24",
                "-an",
                still_seg,
            ]
            proc = await asyncio.to_thread(
                subprocess.run, still_cmd,
                capture_output=True, timeout=60,
            )
            if proc.returncode != 0:
                logger.warning(f"Still segment {i} failed: {proc.stderr[:200]}")
                continue
            segment_paths.append(still_seg)
            concat_lines.append(f"file '{still_seg}'")

        if not concat_lines:
            raise RuntimeError("No segments could be created")

        # Write concat file
        concat_file = os.path.join(tmpdir, "concat.txt")
        with open(concat_file, "w") as f:
            f.write("\n".join(concat_lines))

        # Concatenate all segments
        output_path = os.path.join(tmpdir, "output.mp4")
        concat_cmd = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", concat_file,
            "-c:v", "libx264", "-profile:v", "main", "-level", "4.0",
            "-preset", "fast",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            "-an",
            output_path,
        ]
        proc = await asyncio.to_thread(
            subprocess.run, concat_cmd,
            capture_output=True, timeout=180,
        )
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg concat failed: {stderr[:500]}")

        with open(output_path, "rb") as f:
            data = f.read()

    filename = f"greenlight_{project_id[:8]}.mp4"
    return data, "video/mp4", filename


async def _package_mp4_zip(
    images: list[dict],
    project_id: str,
    resolution: str = "1080p",
    quality: str = "medium",
    aspect_ratio: str = "16:9",
) -> tuple[bytes, str, str]:
    """Export individual video segments (trimmed) as separate MP4 files in a ZIP.

    Each frame's video is trimmed to its duration and packaged individually.
    Frames without video get a still-image MP4 segment.
    """
    import subprocess
    import tempfile
    import os

    width, height = _resolve_output_dims(resolution, aspect_ratio)
    crf = _QUALITY_CRF.get(quality, 23)
    vf = _vf_scale_pad(width, height)

    buf = io.BytesIO()

    with tempfile.TemporaryDirectory() as tmpdir:
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for i, img in enumerate(images):
                duration = _parse_duration_secs(img.get("duration", "4s"))
                trim_in = float(img.get("trim_in", 0))
                label = img["label"]

                if img.get("video_data"):
                    clip_path = os.path.join(tmpdir, f"clip_{i:04d}.mp4")
                    with open(clip_path, "wb") as f:
                        f.write(img["video_data"])

                    out_path = os.path.join(tmpdir, f"{label}.mp4")
                    trim_cmd = [
                        "ffmpeg", "-y",
                    ]
                    if trim_in > 0:
                        trim_cmd += ["-ss", f"{trim_in:.2f}"]
                    trim_cmd += [
                        "-i", clip_path,
                        "-t", str(duration),
                        "-c:v", "libx264", "-profile:v", "main", "-level", "4.0",
                        "-preset", "fast",
                        "-crf", str(crf),
                        "-pix_fmt", "yuv420p",
                        "-vf", vf,
                        "-r", "24",
                        "-movflags", "+faststart",
                        "-an",
                        out_path,
                    ]
                    proc = await asyncio.to_thread(
                        subprocess.run, trim_cmd,
                        capture_output=True, timeout=60,
                    )
                    if proc.returncode == 0:
                        with open(out_path, "rb") as f:
                            zf.writestr(f"{label}.mp4", f.read())
                        continue

                # Fallback: still image segment
                frame_path = os.path.join(tmpdir, f"still_{i:04d}.png")
                try:
                    from PIL import Image
                    pil_img = Image.open(io.BytesIO(img["data"]))
                    pil_img.save(frame_path)
                except ImportError:
                    with open(frame_path, "wb") as f:
                        f.write(img["data"])

                out_path = os.path.join(tmpdir, f"{label}.mp4")
                still_cmd = [
                    "ffmpeg", "-y",
                    "-loop", "1", "-i", frame_path,
                    "-t", str(duration),
                    "-c:v", "libx264", "-profile:v", "main", "-level", "4.0",
                    "-preset", "fast",
                    "-crf", str(crf),
                    "-pix_fmt", "yuv420p",
                    "-vf", vf,
                    "-r", "24",
                    "-movflags", "+faststart",
                    "-an",
                    out_path,
                ]
                proc = await asyncio.to_thread(
                    subprocess.run, still_cmd,
                    capture_output=True, timeout=60,
                )
                if proc.returncode == 0:
                    with open(out_path, "rb") as f:
                        zf.writestr(f"{label}.mp4", f.read())

    filename = f"greenlight_{project_id[:8]}_segments.zip"
    return buf.getvalue(), "application/zip", filename
