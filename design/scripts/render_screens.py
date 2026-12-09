"""Render the HTML sample screens in design/screens/src to PNG files in design/screens.

Uses an installed Chrome or Edge in headless mode, so nothing extra is installed.
Each page declares its viewport width in <meta name="frame" data-width="...">.
The page is shot in a tall window and then cropped to the frame, which is found
as the area that differs from the page backdrop colour (#DAD3C7 in screens.css).

Usage:  python design/scripts/render_screens.py [name-filter]
Needs:  Pillow (pip install pillow), Chrome or Edge.
Fonts and icons load from Google Fonts, so the first run needs a network connection.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "design" / "screens" / "src"
OUT = ROOT / "design" / "screens"
BACKDROP = (0xDA, 0xD3, 0xC7)
SCALE = 2
TALL = 4200

BROWSERS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "google-chrome", "chromium", "msedge",
]


def find_browser() -> str:
    for b in BROWSERS:
        if Path(b).exists() or shutil.which(b):
            return b
    sys.exit("No Chrome or Edge found. Install one or add it to BROWSERS.")


def frame_width(html: str) -> int:
    m = re.search(r'<meta name="frame"[^>]*data-width="(\d+)"', html)
    return int(m.group(1)) if m else 390


def render(browser: str, page: Path, profile: str) -> Path:
    width = frame_width(page.read_text(encoding="utf-8"))
    raw = OUT / f"{page.stem}.raw.png"
    cmd = [
        browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
        f"--user-data-dir={profile}", f"--force-device-scale-factor={SCALE}",
        f"--window-size={width},{TALL}", "--virtual-time-budget=10000",
        f"--screenshot={raw}", page.as_uri(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    img = Image.open(raw).convert("RGB")
    bbox = ImageChops.difference(img, Image.new("RGB", img.size, BACKDROP)).getbbox()
    out = OUT / f"{page.stem}.png"
    (img.crop(bbox) if bbox else img).save(out, optimize=True)
    raw.unlink()
    return out


def main() -> None:
    filt = sys.argv[1] if len(sys.argv) > 1 else ""
    browser = find_browser()
    pages = sorted(p for p in SRC.glob("*.html") if filt in p.name)
    with tempfile.TemporaryDirectory() as profile:
        for page in pages:
            out = render(browser, page, profile)
            w, h = Image.open(out).size
            print(f"{out.relative_to(ROOT)}  {w}x{h}")


if __name__ == "__main__":
    main()
