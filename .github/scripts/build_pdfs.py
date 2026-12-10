"""Build the two Tarot deck PDFs from the 22 Major Arcana card.svg files and 2 card backs.

Usage (run from the project root; needs Pillow and Playwright Chromium):
    python .github/scripts/build_pdfs.py            # writes the PDFs to the project root
    python .github/scripts/build_pdfs.py --out dist

tarot_for_ai_22.pdf has one card per page (parchment card back + 0 through XXI, 23 pages);
tarot_for_ai_22_grid.pdf puts four cards on a page (22 Major Arcana + 2 card backs = 6 full sheets).
All fonts are subset-embedded as WOFF inside each card.svg, so rendering is pixel-identical
across Linux, macOS, and Windows at 300 dpi (70mm x 120mm standard Tarot dimensions).
"""

import argparse
import math
import re
import sys
import tempfile
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DECK_SIZE = 22
DPI, QUALITY = 300, 93
CARD_W, CARD_H = 827, 1417
MARGIN, GAP, COLS, ROWS = 56, 38, 2, 2
PAGE_W = 2 * MARGIN + COLS * CARD_W + (COLS - 1) * GAP
PAGE_H = 2 * MARGIN + ROWS * CARD_H + (ROWS - 1) * GAP
BACKGROUND = (235, 229, 217)


def major_arcana_cards() -> list[Path]:
    pat = re.compile(r"^(0[0-9]|1[0-9]|2[01])_")
    cards = sorted(
        [p.parent for p in ROOT.glob("*/card.svg") if pat.match(p.parent.name)],
        key=lambda p: p.name,
    )
    if len(cards) != DECK_SIZE:
        sys.exit(f"expected {DECK_SIZE} Major Arcana cards, found {len(cards)}: {[c.name for c in cards]}")
    return cards


def rasterize(svg_paths: list[Path], tmp: Path) -> list[Image.Image]:
    images: list[Image.Image] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": CARD_W, "height": CARD_H}, device_scale_factor=1)
        for idx, svg in enumerate(svg_paths):
            png = tmp / f"{idx:02d}_{svg.parent.name}.png"
            page.goto(svg.resolve().as_uri(), wait_until="networkidle")
            page.evaluate("() => document.fonts.ready")
            page.screenshot(path=str(png), clip={"x": 0, "y": 0, "width": CARD_W, "height": CARD_H})
            im = Image.open(png).convert("RGB")
            if im.size != (CARD_W, CARD_H):
                sys.exit(f"{svg}: rendered {im.size}, expected {(CARD_W, CARD_H)}")
            images.append(im)
        browser.close()
    return images


def grid_pages(images: list[Image.Image]) -> list[Image.Image]:
    pages = []
    per_page = COLS * ROWS
    for start in range(0, len(images), per_page):
        chunk = images[start:start + per_page]
        rows = math.ceil(len(chunk) / COLS)
        top = (PAGE_H - rows * CARD_H - (rows - 1) * GAP) // 2
        page = Image.new("RGB", (PAGE_W, PAGE_H), BACKGROUND)
        for i, im in enumerate(chunk):
            r, c = divmod(i, COLS)
            page.paste(im, (MARGIN + c * (CARD_W + GAP), top + r * (CARD_H + GAP)))
        pages.append(page)
    return pages


def save_pdf(pages: list[Image.Image], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pages[0].save(path, save_all=True, append_images=pages[1:], resolution=DPI, quality=QUALITY)
    print(f"{path}: {len(pages)} pages, {path.stat().st_size / 1e6:.1f} MB")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=ROOT, type=Path, help="output directory (default: project root)")
    args = ap.parse_args()

    cards = major_arcana_cards()
    back_light = ROOT / "Back" / "parchment" / "card_back.svg"
    back_dark = ROOT / "Back" / "obsidian" / "card_back.svg"
    if not back_light.exists() or not back_dark.exists():
        sys.exit("missing Back/parchment/card_back.svg or Back/obsidian/card_back.svg")

    svg_order = [c / "card.svg" for c in cards] + [back_light, back_dark]
    with tempfile.TemporaryDirectory() as tmp:
        rendered = rasterize(svg_order, Path(tmp))

    arcana_imgs = rendered[:DECK_SIZE]
    back_light_im, back_dark_im = rendered[DECK_SIZE], rendered[DECK_SIZE + 1]

    # Single-card PDF: parchment back first, then 0..XXI (23 pages)
    save_pdf([back_light_im] + arcana_imgs, args.out / "tarot_for_ai_22.pdf")
    # Grid PDF: 22 Major Arcana + both backs = 24 cards = 6 full 2x2 sheets
    save_pdf(grid_pages(arcana_imgs + [back_light_im, back_dark_im]), args.out / "tarot_for_ai_22_grid.pdf")


if __name__ == "__main__":
    main()
