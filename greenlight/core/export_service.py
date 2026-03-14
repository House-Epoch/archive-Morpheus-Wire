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

EXPORT_FORMATS = {"webp", "png_zip", "jpeg_zip", "pdf", "mp4"}


async def create_export(
    project_id: str,
    run_id: str,
    format: str,
    dal: DAL,
    storage: StorageService,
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
            data, content_type, filename = await _package_mp4(images, project_id)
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
    """
    resolved = []
    for entry in entries:
        url = entry["url"]
        if not url.startswith("http"):
            # It's a storage path — mint a fresh signed URL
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
                    entries.append({
                        "label": f"scene{sn:02d}_frame{fn:03d}",
                        "url": url,
                    })

    return entries


async def _download_images(entries: list[dict]) -> list[dict]:
    """Download images from URLs. Returns list of {label, data, url}."""
    import httpx

    async def download_one(entry: dict) -> Optional[dict]:
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                resp = await client.get(entry["url"])
                resp.raise_for_status()
                return {
                    "label": entry["label"],
                    "data": resp.content,
                    "url": entry["url"],
                }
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


async def _package_mp4(
    images: list[dict], project_id: str
) -> tuple[bytes, str, str]:
    """Package images into an MP4 video using ffmpeg."""
    import subprocess
    import tempfile
    import os

    with tempfile.TemporaryDirectory() as tmpdir:
        # Write frames as numbered PNGs
        for i, img in enumerate(images):
            try:
                from PIL import Image
                pil_img = Image.open(io.BytesIO(img["data"]))
                # Ensure consistent size — resize to largest common dimensions
                pil_img.save(os.path.join(tmpdir, f"frame_{i:04d}.png"))
            except ImportError:
                # Write raw data
                with open(os.path.join(tmpdir, f"frame_{i:04d}.png"), "wb") as f:
                    f.write(img["data"])

        output_path = os.path.join(tmpdir, "output.mp4")

        # FFmpeg: 1 frame per 3 seconds, H.264
        cmd = [
            "ffmpeg", "-y",
            "-framerate", "1/3",
            "-i", os.path.join(tmpdir, "frame_%04d.png"),
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-r", "24",
            output_path,
        ]

        proc = await asyncio.to_thread(
            subprocess.run, cmd,
            capture_output=True, timeout=120,
        )

        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace")
            raise RuntimeError(f"FFmpeg failed: {stderr[:500]}")

        with open(output_path, "rb") as f:
            data = f.read()

    filename = f"greenlight_{project_id[:8]}.mp4"
    return data, "video/mp4", filename
