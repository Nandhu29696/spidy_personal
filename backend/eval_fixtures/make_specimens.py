"""Generates SYNTHETIC test images for the Reader eval. Deliberately generic:
no emblems, no official layouts, invented names and numbers, and a large
"SPECIMEN - NOT A REAL DOCUMENT" watermark. Run with any Python that has Pillow:
    python eval_fixtures/make_specimens.py
"""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).parent / "specimens"
F = "C:/Windows/Fonts/arial.ttf"
FB = "C:/Windows/Fonts/arialbd.ttf"


def font(size, bold=False):
    return ImageFont.truetype(FB if bold else F, size)


def watermark(img):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((img.width * 0.08, img.height * 0.42), "SPECIMEN - NOT A REAL DOCUMENT", font=font(46, True), fill=(200, 0, 0, 90))
    return Image.alpha_composite(img.convert("RGBA"), layer.rotate(12, center=(img.width / 2, img.height / 2)))


def id_card(name, number, issue, expiry, path, glare=False):
    img = Image.new("RGB", (1000, 630), (232, 240, 236))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1000, 90], fill=(30, 90, 80))
    d.text((30, 22), "RESIDENT IDENTITY CARD (SYNTHETIC TEST)", font=font(38, True), fill="white")
    d.rectangle([40, 130, 290, 430], fill=(180, 190, 186))
    d.text((95, 265), "PHOTO", font=font(34), fill=(110, 120, 116))
    rows = [("Name", name), ("ID Number", number), ("Nationality", "Testland"), ("Issue Date", issue), ("Expiry Date", expiry)]
    y = 140
    for label, value in rows:
        d.text((330, y), label, font=font(24), fill=(70, 80, 76))
        d.text((330, y + 28), value, font=font(36, True), fill=(10, 20, 16))
        y += 88
    img = watermark(img)
    if glare:
        g = Image.new("L", img.size, 0)
        ImageDraw.Draw(g).ellipse([300, 180, 900, 560], fill=255)
        g = g.filter(ImageFilter.GaussianBlur(70))
        white = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.composite(white, img, g.point(lambda v: min(255, int(v * 1.15))))
    img.convert("RGB").save(path, quality=90)


def passport_page(path):
    img = Image.new("RGB", (1100, 760), (236, 232, 222))
    d = ImageDraw.Draw(img)
    d.text((40, 30), "PASSPORT  (SYNTHETIC TEST DATA PAGE)", font=font(40, True), fill=(40, 40, 70))
    d.rectangle([40, 110, 320, 470], fill=(190, 186, 176))
    rows = [("Type", "P"), ("Passport No.", "T1234567"), ("Surname", "RAHMAN"), ("Given Names", "AISHA"),
            ("Date of Issue", "12 MAR 2017"), ("Date of Expiry", "11 MAR 2027")]
    y = 110
    for label, value in rows:
        d.text((360, y), label, font=font(22), fill=(80, 80, 90))
        d.text((360, y + 26), value, font=font(34, True), fill=(20, 20, 30))
        y += 74
    d.text((40, 610), "P<TSTRAHMAN<<AISHA<<<<<<<<<<<<<<<<<<<<<<<<<", font=ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 34), fill=(20, 20, 30))
    d.text((40, 660), "T1234567<0TST9001010F2703110<<<<<<<<<<<<<<02", font=ImageFont.truetype("C:/Windows/Fonts/consola.ttf", 34), fill=(20, 20, 30))
    watermark(img).convert("RGB").save(path, quality=90)


def not_a_document(path):
    img = Image.new("RGB", (900, 600), (250, 250, 250))
    d = ImageDraw.Draw(img)
    for i, h in enumerate([120, 300, 210, 420, 260]):
        d.rectangle([100 + i * 150, 520 - h, 200 + i * 150, 520], fill=(90, 140, 220))
    d.text((100, 40), "Quarterly coffee consumption", font=font(36, True), fill=(30, 30, 30))
    img.save(path, quality=90)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    id_card("Rohan Mehta", "784-1990-1234567-1", "2024-12-03", "2026-12-03", OUT / "id_card_clean.jpg")
    id_card("Rohan Mehta", "784-1990-1234567-1", "2024-12-03", "2026-12-03", OUT / "id_card_glare.jpg", glare=True)
    passport_page(OUT / "passport_page.jpg")
    not_a_document(OUT / "not_a_document.jpg")
    print("written to", OUT)
