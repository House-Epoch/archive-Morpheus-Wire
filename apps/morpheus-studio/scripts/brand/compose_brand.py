"""Turn the Chromium-rendered brand art into the files Windows and NSIS use.

    python scripts/brand/compose_brand.py <raw_dir> <installer_dir> <electron_assets_dir> <public_dir>

Writes the multi-size icon.ico (16-256 px, each size drawn for its size), icon.png (512 px),
the installer/uninstaller welcome panels (164x314 BMP) and the inner-page banner (150x57 BMP).
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)


def downsample(path: Path, size: tuple[int, int]) -> Image.Image:
    with Image.open(path) as image:
        return image.convert("RGBA").resize(size, Image.Resampling.LANCZOS)


def flatten(image: Image.Image, background=(5, 8, 15)) -> Image.Image:
    base = Image.new("RGB", image.size, background)
    base.paste(image, mask=image.getchannel("A"))
    return base


def main(raw: Path, installer: Path, assets: Path, public: Path) -> None:
    installer.mkdir(parents=True, exist_ok=True)
    icons = [downsample(raw / f"icon-{size}.png", (size, size)) for size in ICON_SIZES]
    # Each size is its own frame, drawn for that size: Pillow's ICO writer keeps the frames given.
    largest = icons[-1]
    largest.save(installer / "icon.ico", format="ICO", sizes=[(s, s) for s in ICON_SIZES],
                 append_images=icons[:-1])
    big = downsample(raw / "icon-512.png", (512, 512))
    for target in (installer / "icon.png", assets / "icon.png", public / "favicon-512.png"):
        big.save(target)
    downsample(raw / "icon-256.png", (192, 192)).save(public / "favicon-192.png")
    for target in (assets / "icon.ico", public / "favicon.ico"):
        (target).write_bytes((installer / "icon.ico").read_bytes())

    sidebar = flatten(downsample(raw / "sidebar.png", (164, 314)))
    sidebar.save(installer / "installerSidebar.bmp", format="BMP")
    sidebar.save(installer / "uninstallerSidebar.bmp", format="BMP")
    flatten(downsample(raw / "header.png", (150, 57)), (11, 14, 20)).save(installer / "installerHeader.bmp", format="BMP")
    print("composed:", ", ".join(sorted(p.name for p in installer.iterdir() if p.is_file())))


if __name__ == "__main__":
    main(*(Path(arg) for arg in sys.argv[1:5]))
