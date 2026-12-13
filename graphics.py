"""Builds the 1080 x 1350 post images (Instagram 4:5 portrait)."""
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 1080, 1350
FONTS = Path(__file__).parent / "fonts"


def _font(name, size, weight):
    f = ImageFont.truetype(str(FONTS / name), size)
    try:
        f.set_variation_by_axes([weight] if name == "Manrope.ttf" else [72, weight, 0, 0])
    except Exception:
        pass
    return f


def serif(size, weight=700):
    # Fraunces axes: opsz, wght, SOFT, WONK
    return _font("Fraunces.ttf", size, weight)


def sans(size, weight=600):
    return _font("Manrope.ttf", size, weight)


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _wrap(draw, text, font, max_w):
    words, lines, line = text.split(), [], ""
    for w in words:
        test = f"{line} {w}".strip()
        if draw.textlength(test, font=font) <= max_w:
            line = test
        else:
            if line:
                lines.append(line)
            line = w
    if line:
        lines.append(line)
    return lines


def _fit_text(draw, text, make_font, max_w, max_h, start, minimum, spacing=1.18):
    size = start
    while size >= minimum:
        f = make_font(size)
        lines = _wrap(draw, text, f, max_w)
        if len(lines) * size * spacing <= max_h:
            return f, lines, size
        size -= 4
    f = make_font(minimum)
    return f, _wrap(draw, text, f, max_w), minimum


def furfound_card(photo_path, pet, brand, out_path):
    """pet: dict with name, details, shelter, place. brand: colors from config."""
    bg, ink, accent, soft = (_hex(brand[k]) for k in ("background", "ink", "accent", "muted"))
    img = Image.new("RGB", (W, H), bg)

    photo_h = 900
    photo = Image.open(photo_path).convert("RGB")
    photo = ImageOps.fit(photo, (W, photo_h), Image.LANCZOS, centering=(0.5, 0.35))
    img.paste(photo, (0, 0))

    d = ImageDraw.Draw(img)
    pad = 72

    # tag on the photo
    tag = brand.get("tag_text", "Adoptable in {place}").format(place=pet.get("place") or "the US")
    tf = sans(30, 700)
    tw = d.textlength(tag, font=tf)
    d.rounded_rectangle((pad, 56, pad + tw + 48, 56 + 62), radius=31, fill=bg)
    d.text((pad + 24, 56 + 31), tag, font=tf, fill=ink, anchor="lm")

    y = photo_h + 56
    nf, nlines, nsize = _fit_text(d, f"Meet {pet['name']}", serif, W - 2 * pad, 130, 104, 64)
    for ln in nlines[:2]:
        d.text((pad, y), ln, font=nf, fill=ink)
        y += int(nsize * 1.08)

    y += 18
    df = sans(36, 600)
    for ln in _wrap(d, pet["details"], df, W - 2 * pad)[:2]:
        d.text((pad, y), ln, font=df, fill=soft)
        y += 48

    y += 8
    sf = sans(32, 700)
    for ln in _wrap(d, f"{pet['shelter']}  ·  {pet['place']}", sf, W - 2 * pad)[:2]:
        d.text((pad, y), ln, font=sf, fill=accent)
        y += 44

    # footer
    d.line((pad, H - 110, W - pad, H - 110), fill=soft, width=2)
    d.text((pad, H - 60), brand.get("wordmark", "FurFound"), font=serif(44, 800), fill=ink, anchor="lm")
    cta = brand.get("cta", "A new adoptable pet every day")
    d.text((W - pad, H - 60), cta, font=sans(28, 600), fill=soft, anchor="rm")

    img.save(out_path, "JPEG", quality=90)
    return out_path


def anuvio_card(question, number, brand, out_path):
    bg, ink, accent, soft = (_hex(brand[k]) for k in ("background", "ink", "accent", "muted"))
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    pad = 96

    d.rectangle((pad, 140, pad + 88, 148), fill=accent)
    d.text((pad, 190), "INTERVIEW QUESTION", font=sans(34, 800), fill=accent)
    d.text((pad, 238), "OF THE WEEK", font=sans(34, 800), fill=soft)

    top, bottom = 360, H - 260
    qf, qlines, qsize = _fit_text(d, question, serif, W - 2 * pad, bottom - top, 84, 50, spacing=1.22)
    block_h = len(qlines) * qsize * 1.22
    y = top + max(0, (bottom - top - block_h) / 2)
    for ln in qlines:
        d.text((pad, y), ln, font=qf, fill=ink)
        y += qsize * 1.22

    d.line((pad, H - 190, W - pad, H - 190), fill=soft, width=2)
    d.text((pad, H - 120), brand.get("wordmark", "Anuvio"), font=serif(52, 800), fill=ink, anchor="lm")
    d.text((W - pad, H - 120), brand.get("cta", "Answer in the comments"), font=sans(30, 600), fill=soft, anchor="rm")

    img.save(out_path, "JPEG", quality=92)
    return out_path


def ad_card(photo_path, pet, brand, out_path, size=(1080, 1350)):
    """Ad creative: full bleed photo, bold headline, pet tag, App Store call to action."""
    w, h = size
    bg, ink, accent, soft = (_hex(brand[k]) for k in ("background", "ink", "accent", "muted"))
    photo = Image.open(photo_path).convert("RGB")
    img = ImageOps.fit(photo, (w, h), Image.LANCZOS, centering=(0.5, 0.4))

    # darken the bottom so text reads over any photo
    shade = Image.new("L", (1, h))
    start = int(h * 0.45)
    for y in range(h):
        shade.putpixel((0, y), 0 if y < start else min(225, int(((y - start) / (h - start)) ** 0.8 * 300)))
    dark = Image.new("RGB", (w, h), (18, 22, 24))
    img = Image.composite(dark, img, shade.resize((w, h)))

    d = ImageDraw.Draw(img)
    pad = 72
    tall = h > w * 1.5

    # pet tag up top
    tag = f"{pet['name']}  ·  {pet['place']}"
    tf = sans(32, 700)
    tw = d.textlength(tag, font=tf)
    top = 150 if tall else 64
    d.rounded_rectangle((pad, top, pad + tw + 52, top + 66), radius=33, fill=bg)
    d.text((pad + 26, top + 33), tag, font=tf, fill=ink, anchor="lm")

    # bottom block, laid out upward from the button
    btn_h = 104
    btn_y = h - (330 if tall else 225)
    hf, hlines, hsize = _fit_text(d, brand.get("ad_headline", "Your next best friend is already waiting."),
                                  lambda s: serif(s, 800), w - 2 * pad, 300, 104, 64, spacing=1.08)
    sub = brand.get("ad_sub", "Meet one adoptable shelter pet near you every day.")
    sf = sans(38, 600)
    slines = _wrap(d, sub, sf, w - 2 * pad)[:2]
    block = len(hlines) * hsize * 1.08 + 24 + len(slines) * 52 + 40
    y = btn_y - block
    for ln in hlines:
        d.text((pad, y), ln, font=hf, fill=(255, 255, 255))
        y += hsize * 1.08
    y += 24
    for ln in slines:
        d.text((pad, y), ln, font=sf, fill=(230, 230, 228))
        y += 52

    d.rounded_rectangle((pad, btn_y, w - pad, btn_y + btn_h), radius=btn_h // 2, fill=accent)
    d.text((w // 2, btn_y + btn_h // 2), brand.get("ad_cta", "Get FurFound on the App Store"),
           font=sans(40, 800), fill=(255, 255, 255), anchor="mm")
    d.text((w // 2, btn_y + btn_h + 50), brand.get("wordmark", "FurFound"), font=serif(40, 800),
           fill=(255, 255, 255), anchor="mm")

    img.save(out_path, "JPEG", quality=92)
    return out_path


def pinned_cover(photo_path, pet, brand, out_path):
    """Slide 1 of the pinned carousel: a real adoptable pet with the FurFound promise."""
    bg, ink, accent, soft = (_hex(brand[k]) for k in ("background", "ink", "accent", "muted"))
    img = Image.new("RGB", (W, H), bg)
    pad = 88
    photo = ImageOps.fit(Image.open(photo_path).convert("RGB"), (W - 2 * pad, 700), Image.LANCZOS, centering=(0.5, 0.35))
    mask = Image.new("L", photo.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, *photo.size), 48, fill=255)
    img.paste(photo, (pad, 80), mask)
    d = ImageDraw.Draw(img)

    tag = f"Adoptable now  ·  {pet['name']}, {pet['place']}"
    tf = sans(30, 700)
    tw = d.textlength(tag, font=tf)
    d.rounded_rectangle((pad + 28, 110, pad + 28 + tw + 48, 172), radius=31, fill=bg)
    d.text((pad + 52, 141), tag, font=tf, fill=ink, anchor="lm")

    y = 80 + 700 + 52
    for ln in ["One shelter pet.", "Every day."]:
        d.text((pad, y), ln, font=serif(92, 800), fill=ink)
        y += 100
    y += 16
    for ln in _wrap(d, "Meet an adoptable dog or cat near you, every morning on your home screen.", sans(36, 600), W - 2 * pad):
        d.text((pad, y), ln, font=sans(36, 600), fill=soft)
        y += 48
    d.line((pad, H - 120, W - pad, H - 120), fill=soft, width=2)
    d.text((pad, H - 68), brand.get("wordmark", "FurFound"), font=serif(44, 800), fill=ink, anchor="lm")
    d.text((W - pad, H - 68), "1 / 3", font=sans(28, 700), fill=soft, anchor="rm")
    img.save(out_path, "JPEG", quality=93)
    return out_path
