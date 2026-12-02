"""Render a referral as a faxed PDF: typed pages, rasterized at fax resolution, skewed, with speckle.

The PDF has no text layer, so the agent has to read the page images the way it would read a real fax.
Seeded per referral, so a rebuild gives the same pages.
"""

from __future__ import annotations

import io
import random
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas


def _typed_pdf(pages: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    w, h = letter
    for text in pages:
        y = h - 72
        for i, line in enumerate(text.split("\n")):
            font = ("Courier-Bold", 12) if i == 0 else ("Courier", 10.5)
            c.setFont(*font)
            # wrap long lines at ~85 characters
            while line:
                c.drawString(60, y, line[:86])
                line = line[86:]
                y -= 18 if i else 26
        c.showPage()
    c.save()
    return buf.getvalue()


def render(case: dict, out: Path, dpi: int = 110) -> Path:
    rng = random.Random(case["id"])
    doc = pymupdf.open(stream=_typed_pdf(case["pages"]), filetype="pdf")
    images = []
    for page in doc:
        pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        img = img.rotate(rng.uniform(-1.2, 1.2), resample=Image.BICUBIC, expand=False, fillcolor=255)
        px = img.load()
        for _ in range(int(img.width * img.height * 0.0015)):
            px[rng.randrange(img.width), rng.randrange(img.height)] = rng.choice((0, 60, 255))
        img = img.filter(ImageFilter.GaussianBlur(0.35)).point(lambda v: 0 if v < 150 else 255)
        images.append(img.convert("L"))
    out.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(out, "PDF", save_all=True, append_images=images[1:], resolution=dpi)
    return out
