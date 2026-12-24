#!/usr/bin/env python3
"""Paw Print Pour — Shiba Inu Barista Latte Art illustration.

Pure-PIL, deterministic, supersampled procedural renderer that produces a
1024x1024 PNG at /output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png if set).
No randomness, no network access, no external assets.
"""
from __future__ import annotations

import math
import os
from typing import Iterable, Sequence, Tuple

from PIL import Image, ImageChops, ImageDraw, ImageFilter

# ---------------------------------------------------------------------------
# Canvas & rendering configuration
# ---------------------------------------------------------------------------
FINAL_SIZE = 1024
SCALE = 1.5
CW = int(round(FINAL_SIZE * SCALE))  # 1536x1536 working canvas

_RESAMPLE = getattr(Image, "Resampling", Image)
RESAMPLE_BILINEAR = _RESAMPLE.BILINEAR
RESAMPLE_BICUBIC = _RESAMPLE.BICUBIC
RESAMPLE_LANCZOS = _RESAMPLE.LANCZOS

Point = Tuple[float, float]
RGB = Tuple[int, int, int]
RGBA = Tuple[int, int, int, int]

# ---------------------------------------------------------------------------
# Curated warm-cafe palette
# ---------------------------------------------------------------------------
WALL_TOP: RGB = (18, 66, 70)
WALL_MID: RGB = (28, 92, 94)
WALL_BOT: RGB = (16, 52, 56)
WAINSCOT: RGB = (48, 36, 28)
WAINSCOT_HI: RGB = (76, 54, 38)

LAMP_BRASS: RGB = (206, 152, 68)
LAMP_BRASS_D: RGB = (132, 90, 32)
LAMP_SHADE: RGB = (38, 62, 58)
LAMP_SHADE_HI: RGB = (64, 96, 88)
LAMP_BULB: RGB = (255, 240, 196)

WOOD_LIGHT: RGB = (168, 108, 60)
WOOD_MID: RGB = (132, 78, 42)
WOOD_DARK: RGB = (86, 48, 24)
WOOD_EDGE: RGB = (62, 34, 16)

INK: RGB = (44, 24, 16)
INK_SOFT: RGB = (74, 42, 26)

FUR_HI: RGB = (249, 166, 78)
FUR_BASE: RGB = (232, 126, 36)
FUR_MID: RGB = (208, 98, 24)
FUR_DARK: RGB = (166, 70, 16)
CREAM: RGB = (255, 242, 218)
CREAM_SHADE: RGB = (234, 210, 178)
PINK_EAR: RGB = (238, 146, 142)
PINK_EAR_D: RGB = (206, 104, 108)
TONGUE: RGB = (236, 118, 128)
TONGUE_D: RGB = (194, 78, 92)
BLUSH: RGBA = (242, 128, 116, 110)
SWEAT: RGB = (138, 212, 246)
SWEAT_D: RGB = (66, 148, 206)

SHIRT: RGB = (246, 236, 214)
SHIRT_SHADE: RGB = (212, 198, 174)
APRON: RGB = (36, 94, 68)
APRON_HI: RGB = (50, 118, 86)
APRON_DARK: RGB = (22, 62, 44)
STITCH: RGB = (218, 176, 98)
BRASS: RGB = (224, 176, 86)

STEEL_LIGHT: RGB = (238, 244, 250)
STEEL_MID: RGB = (182, 196, 208)
STEEL_DARK: RGB = (98, 114, 128)
STEEL_DEEP: RGB = (62, 74, 86)
STEEL_WARM: RGB = (206, 174, 138)

CUP_RED: RGB = (200, 48, 44)
CUP_RED_HI: RGB = (232, 92, 76)
CUP_RED_D: RGB = (132, 24, 24)
CERAMIC: RGB = (248, 238, 222)
CERAMIC_SHADE: RGB = (212, 194, 170)

COFFEE_DARK: RGB = (68, 34, 16)
COFFEE_MID: RGB = (118, 62, 26)
COFFEE_CREMA: RGB = (158, 90, 42)
FOAM: RGB = (255, 248, 234)
FOAM_WARM: RGB = (246, 228, 198)


# ---------------------------------------------------------------------------
# Color & geometry helpers
# ---------------------------------------------------------------------------
def lerp_color(c0: RGB, c1: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
    )


def rgba(c: RGB, alpha: int) -> RGBA:
    return (c[0], c[1], c[2], max(0, min(255, alpha)))


def s(v: float) -> float:
    return v * SCALE


def sw(v: float) -> int:
    return max(1, int(round(v * SCALE)))


def sr(v: float) -> int:
    return max(0, int(round(v * SCALE)))


def sp(pts: Iterable[Point]) -> list[Point]:
    return [(x * SCALE, y * SCALE) for x, y in pts]


def sbox(x0: float, y0: float, x1: float, y1: float) -> list[float]:
    return [x0 * SCALE, y0 * SCALE, x1 * SCALE, y1 * SCALE]


def quad_bezier(p0: Point, p1: Point, p2: Point, steps: int = 32) -> list[Point]:
    out = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt * mt * p0[0] + 2 * mt * t * p1[0] + t * t * p2[0]
        y = mt * mt * p0[1] + 2 * mt * t * p1[1] + t * t * p2[1]
        out.append((x, y))
    return out


def cubic_bezier(
    p0: Point, p1: Point, p2: Point, p3: Point, steps: int = 36
) -> list[Point]:
    out = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = (
            mt ** 3 * p0[0]
            + 3 * mt ** 2 * t * p1[0]
            + 3 * mt * t ** 2 * p2[0]
            + t ** 3 * p3[0]
        )
        y = (
            mt ** 3 * p0[1]
            + 3 * mt ** 2 * t * p1[1]
            + 3 * mt * t ** 2 * p2[1]
            + t ** 3 * p3[1]
        )
        out.append((x, y))
    return out


def catmull_rom_closed(pts: Sequence[Point], segs: int = 16) -> list[Point]:
    n = len(pts)
    out: list[Point] = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        for j in range(segs):
            t = j / segs
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    return out


def rot_pt(x: float, y: float, cx: float, cy: float, angle: float) -> Point:
    ca, sa = math.cos(angle), math.sin(angle)
    dx, dy = x - cx, y - cy
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


def ellipse_poly(
    cx: float, cy: float, rx: float, ry: float, angle: float = 0.0, steps: int = 48
) -> list[Point]:
    ca, sa = math.cos(angle), math.sin(angle)
    pts = []
    for i in range(steps):
        a = (i / steps) * 2.0 * math.pi
        lx, ly = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    return pts


def heart_poly(
    cx: float, cy: float, scale_x: float, scale_y: float, angle: float = 0.0, steps: int = 64
) -> list[Point]:
    ca, sa = math.cos(angle), math.sin(angle)
    pts = []
    for i in range(steps):
        t = (i / steps) * 2.0 * math.pi
        lx = (16.0 * (math.sin(t) ** 3)) / 16.0 * scale_x
        ly = -(
            13.0 * math.cos(t)
            - 5.0 * math.cos(2 * t)
            - 2.0 * math.cos(3 * t)
            - math.cos(4 * t)
        ) / 16.0 * scale_y
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    return pts


def vertical_gradient(w: int, h: int, stops: Sequence[Tuple[float, RGB]]) -> Image.Image:
    gh = min(256, max(1, h))
    col = Image.new("RGB", (1, gh))
    px = col.load()
    for y in range(gh):
        t = y / max(1, gh - 1)
        for i in range(len(stops) - 1):
            t0, c0 = stops[i]
            t1, c1 = stops[i + 1]
            if t0 <= t <= t1:
                lt = (t - t0) / max(1e-6, t1 - t0)
                px[0, y] = lerp_color(c0, c1, lt)
                break
        else:
            px[0, y] = stops[-1][1]
    return col.resize((int(w), int(h)), RESAMPLE_BILINEAR)


def new_layer() -> Image.Image:
    return Image.new("RGBA", (CW, CW), (0, 0, 0, 0))


def composite(base: Image.Image, layer: Image.Image) -> None:
    base.alpha_composite(layer)


def make_mask(pts: Sequence[Point]) -> Image.Image:
    m = Image.new("L", (CW, CW), 0)
    ImageDraw.Draw(m).polygon(sp(pts), fill=255)
    return m


def fill_poly_clipped(
    base: Image.Image,
    mask: Image.Image,
    draw_fn,
) -> None:
    bbox = mask.getbbox()
    if bbox is None:
        return
    tmp = new_layer()
    draw_fn(tmp, ImageDraw.Draw(tmp, "RGBA"))
    patch = tmp.crop(bbox)
    mask_patch = mask.crop(bbox)
    clipped_a = ImageChops.multiply(patch.getchannel("A"), mask_patch)
    patch.putalpha(clipped_a)
    base.alpha_composite(patch, dest=(bbox[0], bbox[1]))


def stroke_closed(
    d: ImageDraw.ImageDraw, pts: Sequence[Point], color: RGBA, width: float
) -> None:
    p = sp(pts)
    d.line(p + [p[0]], fill=color, width=max(1, int(round(s(width)))), joint="curve")


def stroke_open(
    d: ImageDraw.ImageDraw,
    pts: Sequence[Point],
    color: RGBA,
    width: float,
    round_caps: bool = True,
) -> None:
    p = sp(pts)
    w = max(1, int(round(s(width))))
    d.line(p, fill=color, width=w, joint="curve")
    if round_caps and p:
        r = w * 0.5
        for ex, ey in (p[0], p[-1]):
            d.ellipse([ex - r, ey - r, ex + r, ey + r], fill=color)


def dashed_open(
    d: ImageDraw.ImageDraw,
    pts: Sequence[Point],
    color: RGBA,
    width: float,
    dash: float = 10.0,
    gap: float = 8.0,
) -> None:
    if len(pts) < 2:
        return
    accum = 0.0
    drawing = True
    cur_seg: list[Point] = [pts[0]]
    for i in range(1, len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-6:
            continue
        pos = 0.0
        while pos < seg_len:
            limit = dash if drawing else gap
            step = min(limit - accum, seg_len - pos)
            nx = x0 + (x1 - x0) * ((pos + step) / seg_len)
            ny = y0 + (y1 - y0) * ((pos + step) / seg_len)
            if drawing:
                cur_seg.append((nx, ny))
            accum += step
            pos += step
            if accum >= limit - 1e-6:
                if drawing and len(cur_seg) >= 2:
                    stroke_open(d, cur_seg, color, width, round_caps=True)
                drawing = not drawing
                accum = 0.0
                cur_seg = [(nx, ny)] if drawing else []
    if drawing and len(cur_seg) >= 2:
        stroke_open(d, cur_seg, color, width, round_caps=True)


def add_radial_glow(
    base: Image.Image,
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    color: RGB,
    peak_alpha: int,
    power: float = 1.9,
) -> None:
    # Build only the glow bounding box on a compact grid and resize into place
    gw = 96
    gh = 96
    sx0 = max(0.0, cx - rx)
    sx1 = min(float(FINAL_SIZE), cx + rx)
    sy0 = max(0.0, cy - ry)
    sy1 = min(float(FINAL_SIZE), cy + ry)
    dx0 = max(0, int(math.floor(sx0 * SCALE)))
    dy0 = max(0, int(math.floor(sy0 * SCALE)))
    dx1 = min(CW, int(math.ceil(sx1 * SCALE)))
    dy1 = min(CW, int(math.ceil(sy1 * SCALE)))
    if dx1 <= dx0 or dy1 <= dy0:
        return
    small = Image.new("RGBA", (gw, gh), (0, 0, 0, 0))
    px = small.load()
    span_x = max(1e-6, sx1 - sx0)
    span_y = max(1e-6, sy1 - sy0)
    for y in range(gh):
        fy = sy0 + (y + 0.5) / gh * span_y
        dy = (fy - cy) / ry
        dy2 = dy * dy
        for x in range(gw):
            fx = sx0 + (x + 0.5) / gw * span_x
            dx = (fx - cx) / rx
            r2 = dx * dx + dy2
            if r2 < 1.0:
                a = int(peak_alpha * ((1.0 - math.sqrt(r2)) ** power))
                if a > 0:
                    px[x, y] = (color[0], color[1], color[2], a)
    patch = small.resize((dx1 - dx0, dy1 - dy0), RESAMPLE_BICUBIC)
    base.alpha_composite(patch, dest=(dx0, dy0))


def composite_blurred(base: Image.Image, layer: Image.Image, radius_px: float) -> None:
    """Blur only the non-empty bounding box and composite directly into base."""
    bbox = layer.getbbox()
    if bbox is None:
        return
    r = s(radius_px)
    pad = int(math.ceil(r * 3.0)) + 4
    x0 = max(0, bbox[0] - pad)
    y0 = max(0, bbox[1] - pad)
    x1 = min(CW, bbox[2] + pad)
    y1 = min(CW, bbox[3] + pad)
    patch = layer.crop((x0, y0, x1, y1)).filter(ImageFilter.GaussianBlur(radius=r))
    base.alpha_composite(patch, dest=(x0, y0))


def soft_shadow(
    base: Image.Image, pts: Sequence[Point], color: RGBA, blur_px: float
) -> None:
    layer = new_layer()
    ImageDraw.Draw(layer, "RGBA").polygon(sp(pts), fill=color)
    composite_blurred(base, layer, blur_px)


# ---------------------------------------------------------------------------
# Layer 1: Warm cozy cafe wall, background hints & hanging pendant lamps
# ---------------------------------------------------------------------------
def draw_cafe_background(canvas: Image.Image) -> None:
    wall = vertical_gradient(
        CW,
        CW,
        [
            (0.0, (14, 54, 58)),
            (0.32, WALL_MID),
            (0.58, (22, 74, 76)),
            (1.0, WALL_BOT),
        ],
    ).convert("RGBA")
    canvas.alpha_composite(wall)

    # Warm amber aura behind the Shiba so the silhouette pops instantly
    add_radial_glow(canvas, 390, 320, 470, 410, (255, 206, 132), 72, power=1.75)
    add_radial_glow(canvas, 730, 380, 310, 290, (255, 198, 118), 44, power=1.8)

    # Subtle distant wooden cafe shelf & cups on the far left/right (out of focus)
    bg = new_layer()
    d = ImageDraw.Draw(bg, "RGBA")

    # Subtle wainscoted wall panels
    for x in range(-20, 1060, 128):
        d.rectangle(sbox(x, 320, x + 108, 610), outline=(10, 36, 40, 68), width=sw(3))
        d.rectangle(sbox(x + 8, 328, x + 100, 602), fill=(18, 58, 62, 42))

    # Left background shelf
    d.rounded_rectangle(sbox(-10, 378, 178, 396), radius=sr(5), fill=rgba(WAINSCOT, 195))
    d.rounded_rectangle(sbox(-10, 376, 178, 383), radius=sr(3), fill=rgba(WAINSCOT_HI, 165))
    # Cute out-of-focus coffee jar + mug silhouette on left shelf
    d.rounded_rectangle(sbox(26, 306, 82, 378), radius=sr(10), fill=(124, 92, 66, 160))
    d.rounded_rectangle(sbox(32, 298, 76, 310), radius=sr(4), fill=(92, 66, 48, 180))
    d.rounded_rectangle(sbox(104, 336, 148, 378), radius=sr(8), fill=(196, 182, 162, 130))

    # Right background chalkboard menu (soft hint, zero unreadable text)
    d.rounded_rectangle(sbox(762, 176, 982, 392), radius=sr(12), fill=(64, 46, 34, 210))
    d.rounded_rectangle(sbox(774, 188, 970, 380), radius=sr(6), fill=(26, 40, 38, 225))
    # Soft chalk menu doodles (small cup icon + lines)
    d.rounded_rectangle(sbox(804, 220, 886, 228), radius=sr(4), fill=(240, 226, 198, 90))
    d.rounded_rectangle(sbox(804, 250, 912, 256), radius=sr(3), fill=(240, 226, 198, 65))
    d.rounded_rectangle(sbox(804, 272, 892, 278), radius=sr(3), fill=(240, 226, 198, 55))
    d.rounded_rectangle(sbox(804, 294, 920, 300), radius=sr(3), fill=(240, 226, 198, 55))
    d.arc(sbox(896, 206, 948, 248), 180, 360, fill=(240, 226, 198, 75), width=sw(3))
    d.ellipse(sbox(836, 322, 910, 356), outline=(240, 226, 198, 55), width=sw(3))

    # Soft bokeh orbs
    for bx, by, br, ba in [
        (82, 218, 30, 38),
        (254, 182, 18, 28),
        (684, 152, 24, 34),
        (938, 420, 32, 30),
        (114, 488, 22, 32),
        (718, 258, 16, 28),
    ]:
        d.ellipse(sbox(bx - br, by - br, bx + br, by + br), fill=(255, 220, 146, ba))

    composite_blurred(canvas, bg, 2.8)

    # Warm fairy string lights draped across upper wall
    string_pts = quad_bezier((-24, 34), (490, 108), (1048, 26), steps=48)
    sl = new_layer()
    sd = ImageDraw.Draw(sl, "RGBA")
    stroke_open(sd, string_pts, (14, 38, 40, 220), 3.0)
    for idx in (4, 9, 15, 22, 29, 36, 42):
        lx, ly = string_pts[idx]
        add_radial_glow(canvas, lx, ly + 8, 34, 34, (255, 204, 108), 75, power=1.7)
        sd.ellipse(sbox(lx - 6, ly + 2, lx + 6, ly + 15), fill=rgba(LAMP_BULB, 250))
    composite(canvas, sl)


def draw_pendant_lamp(
    canvas: Image.Image, cx: float, shade_y: float, w: float, h: float
) -> None:
    # Warm conical light beam falling downward
    beam = new_layer()
    bd = ImageDraw.Draw(beam, "RGBA")
    cone_pts = [
        (cx - w * 0.42, shade_y + h - 4),
        (cx + w * 0.42, shade_y + h - 4),
        (cx + w * 2.15, shade_y + h + 320),
        (cx - w * 2.15, shade_y + h + 320),
    ]
    bd.polygon(sp(cone_pts), fill=(255, 214, 134, 24))
    composite_blurred(canvas, beam, 18)

    # Radial warm halo at the bulb
    add_radial_glow(canvas, cx, shade_y + h + 4, w * 1.45, w * 1.15, (255, 210, 120), 108, 1.9)

    layer = new_layer()
    d = ImageDraw.Draw(layer, "RGBA")

    # Hanging cord
    stroke_open(d, [(cx, -10), (cx, shade_y - h * 0.24)], (24, 20, 18, 255), 5.0)
    # Brass socket cap
    d.rounded_rectangle(
        sbox(cx - w * 0.14, shade_y - h * 0.28, cx + w * 0.14, shade_y + 4),
        radius=sr(6),
        fill=rgba(LAMP_BRASS, 255),
        outline=rgba(INK, 255),
        width=sw(2.8),
    )
    d.line(
        sp([(cx - w * 0.05, shade_y - h * 0.22), (cx - w * 0.05, shade_y - 2)]),
        fill=(255, 224, 146, 200),
        width=sw(4),
    )

    # Dome shade
    shade_pts = (
        cubic_bezier(
            (cx - w * 0.52, shade_y + h),
            (cx - w * 0.44, shade_y + h * 0.12),
            (cx - w * 0.18, shade_y - 4),
            (cx, shade_y - 4),
            steps=24,
        )
        + cubic_bezier(
            (cx, shade_y - 4),
            (cx + w * 0.18, shade_y - 4),
            (cx + w * 0.44, shade_y + h * 0.12),
            (cx + w * 0.52, shade_y + h),
            steps=24,
        )[1:]
    )
    mask = make_mask(shade_pts)
    fill_poly_clipped(
        canvas,
        mask,
        lambda t, td: (
            td.polygon(sp(shade_pts), fill=rgba(LAMP_SHADE, 255)),
            td.polygon(
                sp(
                    [
                        (cx - w * 0.44, shade_y + h),
                        (cx - w * 0.28, shade_y + h * 0.05),
                        (cx - w * 0.06, shade_y - 4),
                        (cx - w * 0.16, shade_y + h),
                    ]
                ),
                fill=rgba(LAMP_SHADE_HI, 175),
            ),
            td.rectangle(
                sbox(cx - w * 0.55, shade_y + h - 9, cx + w * 0.55, shade_y + h + 4),
                fill=rgba(LAMP_BRASS, 255),
            ),
        ),
    )

    # Glowing underside opening + bulb
    d.ellipse(
        sbox(cx - w * 0.51, shade_y + h - 10, cx + w * 0.51, shade_y + h + 14),
        fill=(255, 224, 152, 255),
        outline=rgba(INK, 255),
        width=sw(2.8),
    )
    d.ellipse(
        sbox(cx - w * 0.18, shade_y + h - 6, cx + w * 0.18, shade_y + h + 22),
        fill=rgba(LAMP_BULB, 255),
    )
    stroke_closed(d, shade_pts, rgba(INK, 255), 3.0)
    composite(canvas, layer)


# ---------------------------------------------------------------------------
# Layer 2: Shiba torso, shirt, dark green barista apron & paw name tag
# ---------------------------------------------------------------------------
def draw_shiba_body(canvas: Image.Image) -> None:
    # Shoulders / cream knit shirt (with rolled-up sleeves framing both sides)
    shirt_pts = catmull_rom_closed(
        [
            (168, 616),
            (184, 524),
            (256, 464),
            (382, 446),
            (500, 470),
            (552, 534),
            (566, 616),
        ],
        segs=16,
    )
    smask = make_mask(shirt_pts)

    def paint_shirt(t, td):
        td.polygon(sp(shirt_pts), fill=rgba(SHIRT, 255))
        # Subtle shadow along right and bottom folds
        td.polygon(
            sp([(444, 466), (576, 478), (580, 628), (470, 628)]),
            fill=rgba(SHIRT_SHADE, 155),
        )
        # Soft collar curve
        collar = quad_bezier((294, 468), (378, 514), (458, 470))
        stroke_open(td, collar, rgba(SHIRT_SHADE, 225), 11)

    fill_poly_clipped(canvas, smask, paint_shirt)
    out = new_layer()
    od = ImageDraw.Draw(out, "RGBA")
    stroke_closed(od, shirt_pts, rgba(INK, 255), 4.4)
    composite(canvas, out)

    # Apron shoulder straps
    straps = new_layer()
    st_d = ImageDraw.Draw(straps, "RGBA")
    for pts_s in [
        [(270, 468), (294, 464), (316, 524), (288, 528)],
        [(460, 466), (484, 470), (470, 528), (442, 524)],
    ]:
        st_d.polygon(sp(pts_s), fill=rgba(APRON_DARK, 255))
        stroke_closed(st_d, pts_s, rgba(INK, 255), 3.6)
    composite(canvas, straps)

    # Main forest-green barista apron bib
    apron_pts = catmull_rom_closed(
        [
            (256, 512),
            (378, 516),
            (494, 514),
            (516, 626),
            (226, 626),
        ],
        segs=12,
    )
    amask = make_mask(apron_pts)

    def paint_apron(t, td):
        td.polygon(sp(apron_pts), fill=rgba(APRON, 255))
        # Left warm highlight plane & right fold shadow
        td.polygon(
            sp([(218, 506), (356, 506), (344, 636), (210, 636)]),
            fill=rgba(APRON_HI, 108),
        )
        td.polygon(
            sp([(430, 506), (532, 506), (538, 636), (454, 636)]),
            fill=rgba(APRON_DARK, 132),
        )
        # Chin drop shadow cast by Shiba head onto upper bib
        sh = new_layer()
        ImageDraw.Draw(sh, "RGBA").ellipse(sbox(244, 434, 498, 536), fill=(10, 32, 22, 118))
        composite_blurred(t, sh, 11)
        # Brass grommets
        for gx, gy in [(292, 526), (456, 526)]:
            td.ellipse(sbox(gx - 9, gy - 9, gx + 9, gy + 9), fill=rgba(BRASS, 255), outline=rgba(INK, 255), width=sw(2.4))
            td.ellipse(sbox(gx - 3.5, gy - 3.5, gx + 3.5, gy + 3.5), fill=rgba(APRON_DARK, 255))
        # Gold topstitching along upper hem and sides
        dashed_open(td, [(256, 532), (492, 532)], rgba(STITCH, 205), 2.8, dash=9, gap=7)
        dashed_open(td, [(248, 540), (232, 622)], rgba(STITCH, 185), 2.6, dash=9, gap=7)
        dashed_open(td, [(484, 540), (504, 622)], rgba(STITCH, 185), 2.6, dash=9, gap=7)

    fill_poly_clipped(canvas, amask, paint_apron)
    ao = new_layer()
    stroke_closed(ImageDraw.Draw(ao, "RGBA"), apron_pts, rgba(INK, 255), 4.0)
    composite(canvas, ao)

    # Crisp cream barista name tag with red-brown paw icon (clear above counter!)
    tag_layer = new_layer()
    td = ImageDraw.Draw(tag_layer, "RGBA")
    td.rounded_rectangle(sbox(264, 548, 358, 602), radius=sr(10), fill=(12, 34, 24, 120))
    td.rounded_rectangle(
        sbox(260, 542, 354, 596),
        radius=sr(10),
        fill=rgba(CERAMIC, 255),
        outline=rgba(INK, 255),
        width=sw(3.4),
    )
    td.rounded_rectangle(sbox(264, 582, 350, 592), radius=sr(4), fill=rgba(CUP_RED, 225))
    # Crisp miniature paw icon on name tag
    px, py = 287, 565
    td.ellipse(sbox(px - 10, py - 5, px + 10, py + 11), fill=rgba(CUP_RED, 255))
    for tx, ty in [(-11, -9), (-4, -14), (4, -14), (11, -9)]:
        td.ellipse(sbox(px + tx - 4.2, py + ty - 5.2, px + tx + 4.2, py + ty + 5.2), fill=rgba(CUP_RED, 255))
    td.rounded_rectangle(sbox(308, 557, 342, 564), radius=sr(3), fill=rgba(INK, 225))
    td.rounded_rectangle(sbox(308, 570, 334, 576), radius=sr(3), fill=rgba(INK_SOFT, 165))
    composite(canvas, tag_layer)


# ---------------------------------------------------------------------------
# Layer 3: Shiba Inu head — upright ears, urajiro mask, focused eyes,
#          foam speck on nose, tongue tip, sweat drop
# ---------------------------------------------------------------------------
def draw_shiba_ear(
    canvas: Image.Image,
    outer_pts: Sequence[Point],
    inner_pts: Sequence[Point],
    tuft_pts: Sequence[Point],
    flip: bool = False,
) -> None:
    omask = make_mask(outer_pts)

    def paint_ear(t, td):
        td.polygon(sp(outer_pts), fill=rgba(FUR_BASE, 255))
        # Warm rim light along outer edge
        edge_pts = outer_pts[:16] if not flip else outer_pts[14:]
        stroke_open(td, edge_pts, rgba(FUR_HI, 185), 14)
        # Soft base shading
        td.polygon(sp(inner_pts), fill=rgba(PINK_EAR, 255))
        # Deeper inner ear hollow
        ix0 = sum(p[0] for p in inner_pts) / len(inner_pts)
        iy0 = sum(p[1] for p in inner_pts) / len(inner_pts)
        deep_inner = [(ix0 + (x - ix0) * 0.62, iy0 + (y - iy0) * 0.66 - 6) for x, y in inner_pts]
        td.polygon(sp(deep_inner), fill=rgba(PINK_EAR_D, 160))
        # Fluffy cream inner-ear tuft
        td.polygon(sp(tuft_pts), fill=rgba(CREAM, 255))

    fill_poly_clipped(canvas, omask, paint_ear)
    ol = new_layer()
    stroke_closed(ImageDraw.Draw(ol, "RGBA"), outer_pts, rgba(INK, 255), 4.8)
    composite(canvas, ol)


def draw_shiba_head(canvas: Image.Image) -> None:
    # --- Upright Shiba triangle ears (behind crown) ---
    left_outer = (
        cubic_bezier((174, 260), (160, 178), (166, 98), (192, 62), 20)
        + cubic_bezier((192, 62), (242, 82), (294, 128), (324, 184), 20)[1:]
        + [(246, 268)]
    )
    left_inner = (
        cubic_bezier((202, 238), (194, 178), (196, 122), (208, 96), 14)
        + cubic_bezier((208, 96), (246, 118), (278, 152), (296, 198), 14)[1:]
        + [(244, 242)]
    )
    left_tuft = catmull_rom_closed(
        [(204, 238), (222, 188), (238, 206), (254, 176), (272, 212), (296, 206), (244, 250)],
        segs=8,
    )
    draw_shiba_ear(canvas, left_outer, left_inner, left_tuft, flip=False)

    right_outer = (
        cubic_bezier((432, 184), (470, 122), (528, 76), (576, 62), 20)
        + cubic_bezier((576, 62), (602, 102), (604, 188), (586, 268), 20)[1:]
        + [(516, 272)]
    )
    right_inner = (
        cubic_bezier((464, 198), (492, 146), (532, 112), (562, 98), 14)
        + cubic_bezier((562, 98), (574, 134), (572, 188), (558, 240), 14)[1:]
        + [(512, 246)]
    )
    right_tuft = catmull_rom_closed(
        [(464, 210), (494, 184), (510, 210), (528, 188), (546, 224), (560, 242), (512, 254)],
        segs=8,
    )
    draw_shiba_ear(canvas, right_outer, right_inner, right_tuft, flip=True)

    # --- Iconic Shiba head silhouette with fluffy cheeks ---
    head_pts = catmull_rom_closed(
        [
            (378, 130),  # crown
            (486, 152),  # right upper forehead
            (558, 216),  # right temple
            (598, 294),  # right upper cheek
            (620, 354),  # right fluffy cheek tuft tip
            (576, 412),  # right lower cheek
            (488, 466),  # right jaw
            (382, 480),  # chin
            (276, 466),  # left jaw
            (186, 412),  # left lower cheek
            (142, 352),  # left fluffy cheek tuft tip
            (164, 288),  # left upper cheek
            (204, 214),  # left temple
            (274, 152),  # left upper forehead
        ],
        segs=16,
    )
    hmask = make_mask(head_pts)

    def paint_head(t, td):
        # Base warm ginger-orange Shiba coat
        td.polygon(sp(head_pts), fill=rgba(FUR_BASE, 255))

        # Soft forehead sunlit highlight & right/bottom coat depth
        hi = new_layer()
        hd = ImageDraw.Draw(hi, "RGBA")
        hd.ellipse(sbox(204, 132, 496, 306), fill=rgba(FUR_HI, 155))
        composite_blurred(t, hi, 20)

        sh = new_layer()
        sd = ImageDraw.Draw(sh, "RGBA")
        sd.ellipse(sbox(442, 240, 650, 502), fill=rgba(FUR_MID, 128))
        sd.ellipse(sbox(130, 390, 630, 520), fill=rgba(FUR_DARK, 75))
        composite_blurred(t, sh, 22)

        # Classic Shiba cream "urajiro" cheek & muzzle mask
        urajiro_pts = catmull_rom_closed(
            [
                (380, 336),  # bridge dip under nose-line
                (438, 352),  # right inner mask
                (494, 334),  # dip under right eye
                (564, 302),  # sweep up outer right cheek
                (618, 354),  # right cheek puff
                (582, 420),
                (488, 474),
                (382, 488),
                (276, 474),
                (180, 418),
                (144, 352),  # left cheek puff
                (198, 298),  # sweep up outer left cheek
                (268, 330),  # dip under left eye
                (324, 348),  # left inner mask
            ],
            segs=14,
        )
        uf = new_layer()
        ImageDraw.Draw(uf, "RGBA").polygon(sp(urajiro_pts), fill=rgba(CREAM, 235))
        composite_blurred(t, uf, 7)
        td.polygon(sp(urajiro_pts), fill=rgba(CREAM, 255))

        # Soft cream lower-jaw shading
        js = new_layer()
        ImageDraw.Draw(js, "RGBA").ellipse(sbox(214, 424, 548, 514), fill=rgba(CREAM_SHADE, 155))
        composite_blurred(t, js, 14)

        # Subtle orange fur stripe down nose bridge into cream
        nb = new_layer()
        ImageDraw.Draw(nb, "RGBA").ellipse(sbox(350, 260, 414, 376), fill=rgba(FUR_BASE, 95))
        composite_blurred(t, nb, 14)

        # Iconic cream Shiba eyebrow pips (softly blended into forehead fur)
        for ex, ey, ang in [(306, 232, -0.24), (452, 238, 0.24)]:
            ep = ellipse_poly(ex, ey, 24, 13, angle=ang, steps=32)
            eb = new_layer()
            ImageDraw.Draw(eb, "RGBA").polygon(sp(ep), fill=rgba(CREAM, 200))
            composite_blurred(t, eb, 6.0)

        # Soft warm cheek blushes
        bl = new_layer()
        bd = ImageDraw.Draw(bl, "RGBA")
        bd.ellipse(sbox(204, 356, 276, 402), fill=BLUSH)
        bd.ellipse(sbox(488, 362, 560, 408), fill=BLUSH)
        composite_blurred(t, bl, 9)

    fill_poly_clipped(canvas, hmask, paint_head)

    # Crisp dark-brown head ink outline
    hol = new_layer()
    hd = ImageDraw.Draw(hol, "RGBA")
    stroke_closed(hd, head_pts, rgba(INK, 255), 5.0)
    composite(canvas, hol)

    # --- Focused expressive face ---
    face = new_layer()
    fd = ImageDraw.Draw(face, "RGBA")

    # Left & Right eyes: deeply focused downward gaze straight at the pouring stream & cup!
    eye_specs = [
        # (cx, cy, pupil_dx, pupil_dy, brow_p0, brow_p1, brow_p2)
        (298, 298, 13, 18, (240, 256), (298, 255), (346, 284)),
        (456, 306, 11, 18, (518, 266), (464, 263), (414, 288)),
    ]
    for cx, cy, pdx, pdy, bp0, bp1, bp2 in eye_specs:
        eye_poly = ellipse_poly(cx, cy, 42, 34, angle=0.05 if cx < 380 else -0.04, steps=40)
        emask = make_mask(eye_poly)

        def paint_eye(t, td, cx=cx, cy=cy, pdx=pdx, pdy=pdy):
            td.polygon(sp(eye_poly), fill=(255, 252, 246, 255))
            # Soft upper eyelid shadow
            td.ellipse(sbox(cx - 50, cy - 52, cx + 50, cy - 6), fill=(218, 198, 184, 165))
            # Deep espresso iris looking down-right directly at the paw print!
            icx, icy = cx + pdx, cy + pdy
            td.ellipse(sbox(icx - 25, icy - 27, icx + 25, icy + 27), fill=(62, 32, 18, 255))
            td.ellipse(sbox(icx - 20, icy - 21, icx + 20, icy + 21), fill=(124, 66, 30, 255))
            td.ellipse(sbox(icx - 15, icy - 16, icx + 15, icy + 16), fill=(24, 12, 8, 255))
            # Bright warm cafe catchlights
            td.ellipse(sbox(icx - 12, icy - 15, icx - 1, icy - 3), fill=(255, 252, 242, 255))
            td.ellipse(sbox(icx + 5, icy + 4, icx + 12, icy + 11), fill=(255, 238, 204, 235))
            # Lowered focused upper eyelid
            td.polygon(
                sp([(cx - 52, cy - 42), (cx + 52, cy - 42), (cx + 52, cy - 9), (cx - 52, cy - 15)]),
                fill=rgba(FUR_BASE, 255),
            )

        fill_poly_clipped(canvas, emask, paint_eye)
        stroke_closed(fd, eye_poly, rgba(INK, 255), 4.6)
        lash = quad_bezier((cx - 42, cy - 11), (cx, cy - 26), (cx + 42, cy - 8), 20)
        stroke_open(fd, lash, rgba(INK, 255), 6.2)

        brow = quad_bezier(bp0, bp1, bp2, 24)
        stroke_open(fd, brow, rgba(INK, 255), 11.5)

    # --- Cute rounded cream muzzle pads, w-mouth & tongue tip peeking out ---
    fd.ellipse(sbox(306, 356, 384, 424), fill=rgba(CREAM, 245))
    fd.ellipse(sbox(378, 358, 456, 426), fill=rgba(CREAM, 245))

    # Slightly tucked-in tongue tip sticking out the corner in intense concentration
    tongue_pts = catmull_rom_closed(
        [(395, 414), (421, 415), (434, 439), (419, 458), (398, 451), (391, 432)],
        segs=10,
    )
    tmask = make_mask(tongue_pts)

    def paint_tongue(t, td):
        td.polygon(sp(tongue_pts), fill=rgba(TONGUE, 255))
        td.ellipse(sbox(412, 420, 436, 446), fill=(252, 168, 174, 175))
        stroke_open(td, quad_bezier((404, 418), (414, 433), (416, 448)), rgba(TONGUE_D, 230), 3.6)

    fill_poly_clipped(canvas, tmask, paint_tongue)
    stroke_closed(fd, tongue_pts, rgba(INK, 255), 4.0)

    # Determined "w" muzzle mouth lines
    lm = cubic_bezier((322, 412), (344, 438), (374, 428), (380, 404), 24)
    rm = cubic_bezier((380, 404), (386, 428), (416, 438), (438, 412), 24)
    stroke_open(fd, lm, rgba(INK, 255), 5.6)
    stroke_open(fd, rm, rgba(INK, 255), 5.6)
    stroke_open(fd, [(380, 388), (380, 406)], rgba(INK, 255), 5.2)

    # Glossy dark Shiba nose
    nose_pts = catmull_rom_closed(
        [
            (380, 352),
            (412, 354),
            (422, 372),
            (402, 396),
            (380, 402),
            (358, 396),
            (338, 372),
            (348, 354),
        ],
        segs=10,
    )
    fd.polygon(sp(nose_pts), fill=rgba(INK, 255))
    fd.ellipse(sbox(352, 359, 378, 373), fill=(122, 92, 82, 200))
    fd.ellipse(sbox(358, 362, 370, 368), fill=(214, 194, 184, 210))
    fd.ellipse(sbox(355, 376, 368, 385), fill=(16, 8, 6, 230))
    fd.ellipse(sbox(392, 376, 405, 385), fill=(16, 8, 6, 230))

    # Puffy dab of white milk foam perched on his nose (with soft shadow underneath!)
    fd.ellipse(sbox(384, 349, 426, 368), fill=(18, 10, 6, 125))
    foam_nose_pts = catmull_rom_closed(
        [
            (390, 340),
            (404, 333),
            (418, 341),
            (425, 354),
            (412, 362),
            (394, 360),
            (385, 350),
        ],
        segs=8,
    )
    fd.polygon(sp(foam_nose_pts), fill=rgba(FOAM, 255))
    fd.ellipse(sbox(393, 338, 408, 349), fill=(255, 255, 255, 255))
    stroke_closed(fd, foam_nose_pts, rgba(INK_SOFT, 115), 1.6)

    # Delicate whiskers
    for w_pts in [
        quad_bezier((308, 382), (264, 376), (222, 384), 16),
        quad_bezier((306, 398), (262, 402), (220, 416), 16),
        quad_bezier((454, 386), (498, 382), (538, 390), 16),
        quad_bezier((454, 402), (498, 408), (536, 422), 16),
    ]:
        stroke_open(fd, w_pts, rgba(INK_SOFT, 165), 2.4)

    # Subtle glossy sweat drop beside right temple
    sw_pts = (
        cubic_bezier((606, 178), (616, 204), (630, 222), (626, 242), 18)
        + cubic_bezier((626, 242), (622, 260), (590, 260), (586, 242), 18)[1:]
        + cubic_bezier((586, 242), (582, 222), (596, 204), (606, 178), 18)[1:]
    )
    swmask = make_mask(sw_pts)

    def paint_sweat(t, td):
        td.polygon(sp(sw_pts), fill=rgba(SWEAT, 245))
        td.ellipse(sbox(592, 238, 632, 262), fill=rgba(SWEAT_D, 175))
        td.ellipse(sbox(594, 214, 605, 236), fill=(255, 255, 255, 235))

    fill_poly_clipped(canvas, swmask, paint_sweat)
    stroke_closed(fd, sw_pts, rgba(INK, 220), 3.0)

    composite(canvas, face)


# ---------------------------------------------------------------------------
# Layer 4: Wooden cafe counter + scattered roasted coffee beans
# ---------------------------------------------------------------------------
def draw_counter(canvas: Image.Image) -> None:
    counter_y = 606
    cy_px = int(round(s(counter_y)))
    wood_grad = vertical_gradient(
        CW,
        CW - cy_px,
        [
            (0.0, (108, 62, 32)),
            (0.16, WOOD_MID),
            (0.58, WOOD_LIGHT),
            (0.92, (124, 72, 38)),
            (1.0, WOOD_DARK),
        ],
    ).convert("RGBA")
    canvas.alpha_composite(wood_grad, dest=(0, cy_px))

    wl = new_layer()
    wd = ImageDraw.Draw(wl, "RGBA")

    # Warm back edge highlight & subtle bevel molding
    wd.rectangle(sbox(0, counter_y, 1024, counter_y + 10), fill=rgba(WOOD_EDGE, 230))
    wd.rectangle(sbox(0, counter_y + 10, 1024, counter_y + 15), fill=(198, 134, 78, 120))

    # Gentle wood grain curves in subtle perspective
    for idx in range(14):
        y_base = counter_y + 28 + idx * 30
        amp = 5.0 + (idx % 3) * 3.2
        pts = [
            (x, y_base + amp * math.sin((x + idx * 95) / 190.0))
            for x in range(-20, 1060, 24)
        ]
        col = rgba(WOOD_DARK, 58 if idx % 2 == 0 else 36)
        stroke_open(wd, pts, col, 2.2 + (idx % 3) * 0.9)

    # Plank seam lines receding slightly toward center
    for px0, px1 in [(180, 104), (830, 916)]:
        stroke_open(wd, [(px0, counter_y + 12), (px1, 1024)], rgba(WOOD_EDGE, 115), 2.8)

    # Warm lamp pool reflection on wooden counter
    add_radial_glow(canvas, 558, 760, 420, 210, (255, 210, 132), 40, power=1.8)
    composite(canvas, wl)


def draw_coffee_bean(
    canvas: Image.Image, cx: float, cy: float, size: float, angle: float
) -> None:
    # Cast shadow
    sh = ellipse_poly(cx + 5, cy + 7, size * 1.05, size * 0.68, angle=angle, steps=28)
    soft_shadow(canvas, sh, (38, 18, 8, 115), 4.5)

    pts = ellipse_poly(cx, cy, size, size * 0.68, angle=angle, steps=36)
    mask = make_mask(pts)

    def paint_bean(t, td):
        td.polygon(sp(pts), fill=(92, 50, 26, 255))
        hi = ellipse_poly(
            cx - math.sin(angle) * size * 0.16 - math.cos(angle) * size * 0.15,
            cy + math.cos(angle) * size * 0.16 - math.sin(angle) * size * 0.15,
            size * 0.62,
            size * 0.24,
            angle=angle - 0.12,
            steps=24,
        )
        td.polygon(sp(hi), fill=(138, 82, 42, 165))
        # Characteristic curved S-crease
        ca, sa = math.cos(angle), math.sin(angle)
        def tr(lx, ly):
            return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)
        crease = cubic_bezier(
            tr(-size * 0.88, -size * 0.08),
            tr(-size * 0.26, -size * 0.34),
            tr(size * 0.26, size * 0.34),
            tr(size * 0.88, size * 0.08),
            20,
        )
        stroke_open(td, crease, (42, 20, 10, 255), size * 0.15)
        stroke_open(td, crease, (166, 108, 60, 120), size * 0.04)

    fill_poly_clipped(canvas, mask, paint_bean)
    bl = new_layer()
    stroke_closed(ImageDraw.Draw(bl, "RGBA"), pts, rgba(INK, 235), 2.8)
    composite(canvas, bl)


# ---------------------------------------------------------------------------
# Layer 5: Foreground hero — Cream saucer, big red ceramic cup, paw-print latte art
# ---------------------------------------------------------------------------
def draw_cup_and_latte_art(canvas: Image.Image) -> None:
    cx = 556.0
    rim_y = 724.0
    rim_rx = 208.0
    rim_ry = 94.0

    # Grounded ambient occlusion shadow beneath saucer
    saucer_cx, saucer_cy = cx, 918.0
    soft_shadow(
        canvas,
        ellipse_poly(saucer_cx + 12, saucer_cy + 16, 274, 72, steps=48),
        (30, 14, 6, 145),
        14.0,
    )

    # Cream ceramic saucer
    sl = new_layer()
    sd = ImageDraw.Draw(sl, "RGBA")
    saucer_pts = ellipse_poly(saucer_cx, saucer_cy, 266, 66, steps=64)
    saucer_edge_pts = ellipse_poly(saucer_cx, saucer_cy + 10, 264, 62, steps=64)
    sd.polygon(sp(saucer_edge_pts), fill=rgba(CERAMIC_SHADE, 255))
    stroke_closed(sd, saucer_edge_pts, rgba(INK, 255), 3.8)
    sd.polygon(sp(saucer_pts), fill=rgba(CERAMIC, 255))
    inner_saucer = ellipse_poly(saucer_cx, saucer_cy + 2, 198, 46, steps=56)
    sd.polygon(sp(inner_saucer), fill=(224, 208, 184, 255))
    stroke_closed(sd, ellipse_poly(saucer_cx, saucer_cy, 248, 59, steps=56), rgba(BRASS, 155), 2.4)
    stroke_closed(sd, saucer_pts, rgba(INK, 255), 4.0)
    composite(canvas, sl)

    # Contact shadow of cup base inside saucer
    soft_shadow(
        canvas,
        ellipse_poly(cx + 8, saucer_cy + 4, 156, 40, steps=40),
        (56, 22, 12, 125),
        9.0,
    )

    # Red ceramic cup handle (cleanly attached behind/into right cup edge)
    hl = new_layer()
    hd = ImageDraw.Draw(hl, "RGBA")
    handle_outer = cubic_bezier((726, 744), (868, 720), (854, 888), (702, 878), 36)
    handle_inner = cubic_bezier((728, 770), (824, 754), (816, 858), (702, 852), 36)
    handle_ring = handle_outer + list(reversed(handle_inner))
    hmask = make_mask(handle_ring)

    def paint_handle(t, td):
        td.polygon(sp(handle_ring), fill=rgba(CUP_RED, 255))
        stroke_open(
            td,
            cubic_bezier((742, 752), (852, 734), (848, 824), (812, 858), 28),
            rgba(CUP_RED_HI, 195),
            10.5,
        )
        stroke_open(
            td,
            cubic_bezier((742, 770), (816, 764), (812, 852), (716, 860), 28),
            rgba(CUP_RED_D, 180),
            8.5,
        )

    fill_poly_clipped(canvas, hmask, paint_handle)
    stroke_open(hd, handle_outer, rgba(INK, 255), 4.6)
    stroke_open(hd, handle_inner, rgba(INK, 255), 4.6)
    composite(canvas, hl)

    # Big red ceramic cup body
    cup_body_pts = (
        [(cx - rim_rx + 2, rim_y)]
        + cubic_bezier(
            (cx - rim_rx + 2, rim_y),
            (cx - rim_rx + 6, rim_y + 116),
            (cx - 160, 918),
            (cx - 110, 930),
            28,
        )[1:]
        + quad_bezier((cx - 110, 930), (cx, 958), (cx + 110, 930), 28)[1:]
        + cubic_bezier(
            (cx + 110, 930),
            (cx + 160, 918),
            (cx + rim_rx - 6, rim_y + 116),
            (cx + rim_rx - 2, rim_y),
            28,
        )[1:]
    )
    cmask = make_mask(cup_body_pts)

    def paint_cup_body(t, td):
        td.polygon(sp(cup_body_pts), fill=rgba(CUP_RED, 255))
        # Smooth curved left ceramic glaze highlight (softly blurred, no hard bar!)
        hi = new_layer()
        hid = ImageDraw.Draw(hi, "RGBA")
        hi_pts = (
            cubic_bezier((cx - 178, rim_y + 16), (cx - 174, 830), (cx - 138, 900), (cx - 98, 924), 20)
            + [(cx - 56, 934)]
            + cubic_bezier((cx - 56, 934), (cx - 94, 898), (cx - 116, 824), (cx - 116, rim_y + 16), 20)[1:]
        )
        hid.polygon(sp(hi_pts), fill=rgba(CUP_RED_HI, 175))
        composite_blurred(t, hi, 9)

        glint = new_layer()
        gd = ImageDraw.Draw(glint, "RGBA")
        glint_curve = cubic_bezier((cx - 158, rim_y + 52), (cx - 154, 818), (cx - 130, 868), (cx - 108, 892), 20)
        stroke_open(gd, glint_curve, (255, 224, 214, 155), 7.5)
        composite_blurred(t, glint, 2.2)

        # Right side deep curved glaze shadow
        sh = new_layer()
        ImageDraw.Draw(sh, "RGBA").ellipse(sbox(cx + 46, rim_y + 10, cx + 260, 970), fill=rgba(CUP_RED_D, 185))
        composite_blurred(t, sh, 20)

        # Soft underside base rim shadow
        us = new_layer()
        ImageDraw.Draw(us, "RGBA").ellipse(sbox(cx - 172, 904, cx + 172, 978), fill=(76, 12, 12, 130))
        composite_blurred(t, us, 8)

    fill_poly_clipped(canvas, cmask, paint_cup_body)
    cl = new_layer()
    stroke_closed(ImageDraw.Draw(cl, "RGBA"), cup_body_pts, rgba(INK, 255), 4.8)
    composite(canvas, cl)

    # Thick cream ceramic rim (shows glaze depth)
    rl = new_layer()
    rd = ImageDraw.Draw(rl, "RGBA")
    outer_rim = ellipse_poly(cx, rim_y, rim_rx, rim_ry, steps=64)
    rd.polygon(sp(outer_rim), fill=rgba(CERAMIC, 255))
    stroke_open(
        rd,
        ellipse_poly(cx, rim_y, rim_rx - 3, rim_ry - 3, steps=64)[32:54],
        (255, 254, 248, 225),
        5.0,
    )
    stroke_closed(rd, outer_rim, rgba(INK, 255), 4.4)
    composite(canvas, rl)

    # Rich espresso crema surface inside the cup
    coffee_rx = rim_rx - 20
    coffee_ry = rim_ry - 16
    coffee_pts = ellipse_poly(cx, rim_y + 2, coffee_rx, coffee_ry, steps=64)
    cof_mask = make_mask(coffee_pts)

    def paint_coffee(t, td):
        td.polygon(sp(coffee_pts), fill=rgba(COFFEE_MID, 255))
        crema_ring = new_layer()
        ImageDraw.Draw(crema_ring, "RGBA").ellipse(
            sbox(cx - coffee_rx + 8, rim_y + 2 - coffee_ry + 7, cx + coffee_rx - 8, rim_y + 2 + coffee_ry - 7),
            outline=rgba(COFFEE_CREMA, 200),
            width=sw(22),
        )
        composite_blurred(t, crema_ring, 8)

        ds = new_layer()
        ImageDraw.Draw(ds, "RGBA").ellipse(
            sbox(cx - coffee_rx - 10, rim_y - coffee_ry - 26, cx + coffee_rx + 10, rim_y + 18),
            fill=rgba(COFFEE_DARK, 150),
        )
        composite_blurred(t, ds, 16)

        # -----------------------------------------------------------------
        # HERO LATTE ART: Big cream paw print with crisp espresso heart!
        # Stream hits cleanly at (556, 704) right between middle toes!
        # -----------------------------------------------------------------
        art_cx = cx
        art_cy = rim_y + 16.0  # y = 740

        soft_art = new_layer()
        sad = ImageDraw.Draw(soft_art, "RGBA")
        pad_pts = catmull_rom_closed(
            [
                (art_cx, art_cy - 18),
                (art_cx + 48, art_cy - 10),
                (art_cx + 72, art_cy + 16),
                (art_cx + 52, art_cy + 42),
                (art_cx + 16, art_cy + 42),
                (art_cx, art_cy + 36),
                (art_cx - 16, art_cy + 42),
                (art_cx - 52, art_cy + 42),
                (art_cx - 72, art_cy + 16),
                (art_cx - 48, art_cy - 10),
            ],
            segs=10,
        )
        sad.polygon(sp(pad_pts), fill=rgba(FOAM_WARM, 195))

        # Balanced 4 toe beans arranged with a clean center gap for the milk stream!
        toes = [
            (art_cx - 98, art_cy - 14, 24, 15, -0.44),
            (art_cx - 46, art_cy - 44, 26, 16, -0.22),
            (art_cx + 46, art_cy - 44, 26, 16, 0.22),
            (art_cx + 98, art_cy - 14, 24, 15, 0.44),
        ]
        for tx, ty, rx, ry, ang in toes:
            sad.polygon(sp(ellipse_poly(tx, ty, rx + 3, ry + 2.5, angle=ang, steps=32)), fill=rgba(FOAM_WARM, 190))

        composite_blurred(t, soft_art, 3.0)

        # Crisp microfoam paw pad + 4 toes with subtle glossy foam dome highlights
        td.polygon(sp(pad_pts), fill=(255, 251, 240, 255))
        td.polygon(
            sp(ellipse_poly(art_cx - 34, art_cy + 10, 22, 13, angle=-0.2, steps=24)),
            fill=(255, 255, 255, 175),
        )
        td.polygon(
            sp(ellipse_poly(art_cx + 34, art_cy + 10, 22, 13, angle=0.2, steps=24)),
            fill=(255, 255, 255, 175),
        )
        for tx, ty, rx, ry, ang in toes:
            td.polygon(sp(ellipse_poly(tx, ty, rx, ry, angle=ang, steps=32)), fill=(255, 251, 240, 255))
            td.polygon(
                sp(ellipse_poly(tx - 2, ty - 2, rx * 0.64, ry * 0.58, angle=ang, steps=24)),
                fill=(255, 255, 255, 210),
            )

        # High-contrast espresso-brown HEART nested cleanly in the center of the main pad
        h_pts = heart_poly(art_cx, art_cy + 14, scale_x=28.5, scale_y=21.0, angle=0.0, steps=64)
        td.polygon(sp(h_pts), fill=(86, 44, 20, 255))
        h_inner = heart_poly(art_cx, art_cy + 15, scale_x=20.0, scale_y=14.8, angle=0.0, steps=48)
        td.polygon(sp(h_inner), fill=(54, 26, 12, 240))

        # Subtle micro-ripples tucked neatly in the espresso gap between middle toes
        rx_hit, ry_hit = 556.0, 706.0
        for rr_x, rr_y, al in [(16, 7, 185), (27, 11, 115), (38, 16, 62)]:
            td.ellipse(
                sbox(rx_hit - rr_x, ry_hit - rr_y, rx_hit + rr_x, ry_hit + rr_y),
                outline=(255, 246, 226, al),
                width=sw(2.0),
            )

    fill_poly_clipped(canvas, cof_mask, paint_coffee)
    co = new_layer()
    stroke_closed(ImageDraw.Draw(co, "RGBA"), coffee_pts, rgba(INK_SOFT, 195), 2.8)
    composite(canvas, co)


# ---------------------------------------------------------------------------
# Layer 6: Left paw steadying saucer + Right arm -> Steel pitcher -> Gripping paw
# ---------------------------------------------------------------------------
def draw_left_paw(canvas: Image.Image) -> None:
    # Rolled-up cream shirt sleeve emerging cleanly from left shoulder behind table
    sleeve_pts = catmull_rom_closed(
        [
            (182, 526),
            (242, 534),
            (238, 594),
            (164, 590),
        ],
        segs=10,
    )
    sl_mask = make_mask(sleeve_pts)

    def paint_left_sleeve(t, td):
        td.polygon(sp(sleeve_pts), fill=rgba(SHIRT, 255))
        td.polygon(sp([(146, 576), (250, 576), (250, 608), (146, 608)]), fill=rgba(SHIRT_SHADE, 180))

    fill_poly_clipped(canvas, sl_mask, paint_left_sleeve)
    sl_out = new_layer()
    stroke_closed(ImageDraw.Draw(sl_out, "RGBA"), sleeve_pts, rgba(INK, 255), 4.2)
    composite(canvas, sl_out)

    # Soft grounded shadow of forearm resting on wooden counter
    soft_shadow(
        canvas,
        catmull_rom_closed(
            [(162, 616), (234, 616), (288, 796), (298, 868), (222, 868), (156, 718)],
            segs=10,
        ),
        (36, 16, 6, 105),
        10.0,
    )

    # Continuous furry orange forearm coming cleanly out of the sleeve (NO seam!)
    arm_pts = catmull_rom_closed(
        [
            (164, 586),
            (232, 586),
            (266, 704),
            (318, 814),
            (266, 860),
            (204, 782),
            (152, 670),
        ],
        segs=14,
    )
    amask = make_mask(arm_pts)

    def paint_arm(t, td):
        td.polygon(sp(arm_pts), fill=rgba(FUR_BASE, 255))
        # Smooth volumetric left highlight & right shadow (softly blurred!)
        hi = new_layer()
        ImageDraw.Draw(hi, "RGBA").ellipse(sbox(122, 578, 224, 838), fill=rgba(FUR_HI, 135))
        composite_blurred(t, hi, 16)
        sh = new_layer()
        ImageDraw.Draw(sh, "RGBA").ellipse(sbox(226, 618, 356, 874), fill=rgba(FUR_MID, 145))
        composite_blurred(t, sh, 18)
        # Subtle white-cream inner cuff transition near wrist
        wrist = new_layer()
        ImageDraw.Draw(wrist, "RGBA").ellipse(sbox(238, 788, 336, 882), fill=rgba(CREAM, 140))
        composite_blurred(t, wrist, 12)

    fill_poly_clipped(canvas, amask, paint_arm)
    al = new_layer()
    stroke_closed(ImageDraw.Draw(al, "RGBA"), arm_pts, rgba(INK, 255), 4.6)
    composite(canvas, al)

    # Cute fluffy paw resting softly beside/lightly on left rim of saucer
    soft_shadow(
        canvas,
        ellipse_poly(312, 872, 64, 34, angle=0.14, steps=32),
        (40, 18, 8, 125),
        7.0,
    )
    paw_pts = catmull_rom_closed(
        [
            (248, 822),
            (294, 800),
            (356, 820),
            (374, 858),
            (342, 894),
            (276, 892),
            (238, 862),
        ],
        segs=12,
    )
    pmask = make_mask(paw_pts)

    def paint_paw(t, td):
        td.polygon(sp(paw_pts), fill=rgba(FUR_BASE, 255))
        cf = new_layer()
        ImageDraw.Draw(cf, "RGBA").polygon(
            sp(ellipse_poly(324, 860, 56, 38, angle=0.12, steps=32)),
            fill=rgba(CREAM, 245),
        )
        composite_blurred(t, cf, 5)
        for crease in [
            quad_bezier((316, 818), (332, 838), (332, 864), 14),
            quad_bezier((342, 828), (354, 846), (352, 868), 14),
            quad_bezier((292, 828), (308, 850), (306, 876), 14),
        ]:
            stroke_open(td, crease, rgba(INK_SOFT, 235), 3.6)

    fill_poly_clipped(canvas, pmask, paint_paw)
    pl = new_layer()
    stroke_closed(ImageDraw.Draw(pl, "RGBA"), paw_pts, rgba(INK, 255), 4.4)
    composite(canvas, pl)


def draw_right_arm_and_pitcher(canvas: Image.Image) -> Point:
    # Tilted steel pitcher geometry (computed up front so arm & grip align!)
    pcx, pcy = 736.0, 480.0
    ang = -0.46

    def tp(lx: float, ly: float) -> Point:
        return rot_pt(pcx + lx, pcy + ly, pcx, pcy, ang)

    gp_cx, gp_cy = tp(134, 14)

    # 1. Right arm coming naturally from right shirt shoulder -> curved behind pitcher -> wrist into gripping paw!
    r_sleeve = catmull_rom_closed(
        [(486, 496), (534, 512), (532, 574), (484, 566)],
        segs=10,
    )
    arm_pts = catmull_rom_closed(
        [
            (516, 518),
            (646, 536),
            (788, 522),
            (848, 466),
            (886, 486),
            (850, 564),
            (736, 594),
            (512, 572),
        ],
        segs=14,
    )
    amask = make_mask(arm_pts)

    def paint_r_arm(t, td):
        td.polygon(sp(arm_pts), fill=rgba(FUR_BASE, 255))
        hi = new_layer()
        ImageDraw.Draw(hi, "RGBA").polygon(
            sp([(508, 502), (766, 506), (856, 456), (846, 508), (710, 554), (508, 540)]),
            fill=rgba(FUR_HI, 128),
        )
        composite_blurred(t, hi, 10)
        sh = new_layer()
        ImageDraw.Draw(sh, "RGBA").polygon(
            sp([(508, 546), (766, 546), (898, 486), (892, 610), (508, 610)]),
            fill=rgba(FUR_MID, 148),
        )
        composite_blurred(t, sh, 12)
        # Cream Shiba underside fur stripe curving smoothly along forearm!
        uf = new_layer()
        ImageDraw.Draw(uf, "RGBA").polygon(
            sp([(522, 554), (748, 564), (848, 524), (844, 568), (734, 602), (518, 582)]),
            fill=rgba(CREAM, 200),
        )
        composite_blurred(t, uf, 8)

    fill_poly_clipped(canvas, amask, paint_r_arm)
    al = new_layer()
    stroke_closed(ImageDraw.Draw(al, "RGBA"), arm_pts, rgba(INK, 255), 4.6)
    composite(canvas, al)

    # Rolled-up cream shirt sleeve cuff wrapping right shoulder arm joint
    rsm = make_mask(r_sleeve)
    fill_poly_clipped(
        canvas,
        rsm,
        lambda t, td: (
            td.polygon(sp(r_sleeve), fill=rgba(SHIRT, 255)),
            td.polygon(sp([(506, 496), (546, 496), (546, 588), (506, 588)]), fill=rgba(SHIRT_SHADE, 155)),
            stroke_open(td, [(506, 504), (506, 566)], rgba(INK_SOFT, 110), 2.4),
        ),
    )
    rsl = new_layer()
    stroke_closed(ImageDraw.Draw(rsl, "RGBA"), r_sleeve, rgba(INK, 255), 4.2)
    composite(canvas, rsl)

    # 2. Pitcher Handle (attached solidly behind right edge of steel pitcher)
    h_outer = cubic_bezier(tp(82, -46), tp(198, -68), tp(186, 108), tp(76, 86), 34)
    h_inner = cubic_bezier(tp(82, -24), tp(162, -42), tp(154, 82), tp(76, 64), 34)
    h_ring = h_outer + list(reversed(h_inner))
    hmask = make_mask(h_ring)

    def paint_p_handle(t, td):
        td.polygon(sp(h_ring), fill=rgba(STEEL_MID, 255))
        stroke_open(
            td,
            cubic_bezier(tp(92, -38), tp(186, -54), tp(178, 86), tp(88, 76), 28),
            rgba(STEEL_LIGHT, 215),
            8.0,
        )
        stroke_open(
            td,
            cubic_bezier(tp(86, -24), tp(160, -34), tp(152, 76), tp(86, 64), 28),
            rgba(STEEL_DEEP, 180),
            6.0,
        )

    fill_poly_clipped(canvas, hmask, paint_p_handle)
    phl = new_layer()
    phd = ImageDraw.Draw(phl, "RGBA")
    stroke_open(phd, h_outer, rgba(INK, 255), 4.2)
    stroke_open(phd, h_inner, rgba(INK, 255), 4.2)
    composite(canvas, phl)

    # 3. Main Pitcher Body + smoothly integrated flared spout
    body_pts = (
        cubic_bezier(tp(-84, -76), tp(-116, -78), tp(-142, -88), tp(-154, -84), 16)
        + cubic_bezier(tp(-154, -84), tp(-142, -62), tp(-108, -32), tp(-94, -4), 18)[1:]
        + cubic_bezier(tp(-94, -4), tp(-92, 34), tp(-88, 68), tp(-82, 100), 18)[1:]
        + quad_bezier(tp(-82, 100), tp(0, 128), tp(86, 98), 24)[1:]
        + cubic_bezier(tp(86, 98), tp(96, 38), tp(90, -28), tp(86, -74), 20)[1:]
    )
    bmask = make_mask(body_pts)

    def paint_pitcher_body(t, td):
        td.polygon(sp(body_pts), fill=rgba(STEEL_MID, 255))
        bands = [
            (-128, -54, STEEL_DARK, 195),
            (-54, -22, STEEL_LIGHT, 238),
            (-22, 6, (255, 255, 255), 224),
            (6, 38, STEEL_MID, 200),
            (38, 72, STEEL_DARK, 210),
            (72, 106, STEEL_DEEP, 200),
        ]
        for bx0, bx1, col, al in bands:
            td.polygon(
                sp([tp(bx0, -108), tp(bx1, -108), tp(bx1, 134), tp(bx0, 134)]),
                fill=rgba(col, al),
            )
        wb = new_layer()
        ImageDraw.Draw(wb, "RGBA").polygon(
            sp([tp(-82, 34), tp(28, 34), tp(36, 120), tp(-80, 120)]),
            fill=rgba(STEEL_WARM, 95),
        )
        composite_blurred(t, wb, 10)
        stroke_open(td, [tp(-150, -82), tp(-84, -52)], rgba(STEEL_DEEP, 190), 3.6)

    fill_poly_clipped(canvas, bmask, paint_pitcher_body)
    pbl = new_layer()
    stroke_closed(ImageDraw.Draw(pbl, "RGBA"), body_pts, rgba(INK, 255), 4.4)
    composite(canvas, pbl)

    # 4. Top Elliptical Rim + VISIBLE Creamy White Steamed Milk Inside!
    rim_outer = ellipse_poly(tp(0, -76)[0], tp(0, -76)[1], 88, 28, angle=ang, steps=56)
    rim_inner = ellipse_poly(tp(0, -74)[0], tp(0, -74)[1], 74, 21, angle=ang, steps=56)
    rl = new_layer()
    rd = ImageDraw.Draw(rl, "RGBA")
    rd.polygon(sp(rim_outer), fill=rgba(STEEL_DARK, 255))
    rd.polygon(sp(rim_inner), fill=rgba(STEEL_DEEP, 255))
    composite(canvas, rl)

    # Milk surface composited *on top of* dark rim_inner, clipped strictly inside rim_inner!
    milk_poly = ellipse_poly(tp(-14, -67)[0], tp(-14, -67)[1], 68, 20, angle=ang, steps=48)
    mmask = make_mask(rim_inner)

    def paint_milk_inside(t, td):
        td.polygon(sp(milk_poly), fill=rgba(FOAM_WARM, 255))
        td.polygon(
            sp(ellipse_poly(tp(-18, -69)[0], tp(-18, -69)[1], 56, 15, angle=ang, steps=40)),
            fill=(255, 252, 245, 255),
        )
        # Soft glossy microfoam swirl crescent
        stroke_open(
            td,
            quad_bezier(tp(-52, -70), tp(-14, -80), tp(24, -72), 20),
            (255, 255, 255, 235),
            4.5,
        )

    fill_poly_clipped(canvas, mmask, paint_milk_inside)
    rim_out = new_layer()
    stroke_closed(ImageDraw.Draw(rim_out, "RGBA"), rim_outer, rgba(INK, 255), 4.0)
    composite(canvas, rim_out)

    # 5. Right Shiba Paw WRAPPED FIRMLY AROUND the outer steel handle!
    # Drawn AFTER handle & arm so curled fingers clasp solidly over the steel bar!
    paw_wrap_pts = catmull_rom_closed(
        [
            rot_pt(gp_cx - 32, gp_cy - 34, gp_cx, gp_cy, ang + 0.14),
            rot_pt(gp_cx + 18, gp_cy - 36, gp_cx, gp_cy, ang + 0.14),
            rot_pt(gp_cx + 42, gp_cy - 8, gp_cx, gp_cy, ang + 0.14),
            rot_pt(gp_cx + 40, gp_cy + 30, gp_cx, gp_cy, ang + 0.14),
            rot_pt(gp_cx + 14, gp_cy + 50, gp_cx, gp_cy, ang + 0.14),
            rot_pt(gp_cx - 26, gp_cy + 42, gp_cx, gp_cy, ang + 0.14),
            rot_pt(gp_cx - 42, gp_cy + 10, gp_cx, gp_cy, ang + 0.14),
        ],
        segs=12,
    )
    gmask = make_mask(paw_wrap_pts)

    def paint_grip_paw(t, td):
        td.polygon(sp(paw_wrap_pts), fill=rgba(FUR_BASE, 255))
        cf = new_layer()
        ImageDraw.Draw(cf, "RGBA").polygon(
            sp(ellipse_poly(gp_cx - 20, gp_cy + 4, 24, 34, angle=ang + 0.1, steps=28)),
            fill=rgba(CREAM, 235),
        )
        composite_blurred(t, cf, 4)
        sh = new_layer()
        ImageDraw.Draw(sh, "RGBA").ellipse(sbox(gp_cx - 38, gp_cy + 14, gp_cx + 46, gp_cy + 62), fill=rgba(FUR_MID, 125))
        composite_blurred(t, sh, 8)
        # Crisp curled gripping fingers overlapping the handle cleanly
        for dy in (-15, 5, 25):
            p0 = rot_pt(gp_cx - 34, gp_cy + dy, gp_cx, gp_cy, ang + 0.14)
            p1 = rot_pt(gp_cx - 8, gp_cy + dy - 4, gp_cx, gp_cy, ang + 0.14)
            p2 = rot_pt(gp_cx + 20, gp_cy + dy, gp_cx, gp_cy, ang + 0.14)
            stroke_open(td, quad_bezier(p0, p1, p2, 14), rgba(INK_SOFT, 235), 3.8)

    fill_poly_clipped(canvas, gmask, paint_grip_paw)
    gpl = new_layer()
    stroke_closed(ImageDraw.Draw(gpl, "RGBA"), paw_wrap_pts, rgba(INK, 255), 4.2)
    composite(canvas, gpl)

    return tp(-150, -82)


# ---------------------------------------------------------------------------
# Layer 7: Continuous pouring milk stream, splash, steam wisps & finish
# ---------------------------------------------------------------------------
def draw_milk_stream(canvas: Image.Image, spout_tip: Point) -> None:
    sx, sy = spout_tip
    ex, ey = 556.0, 706.0  # hits cleanly between the middle toes, above the heart!

    center_pts = cubic_bezier(
        (sx, sy + 2),
        (sx - 12, sy + 64),
        (ex + 4, ey - 84),
        (ex, ey),
        steps=40,
    )
    left_edge = []
    right_edge = []
    n = len(center_pts)
    for i, (px, py) in enumerate(center_pts):
        t = i / max(1, n - 1)
        half_w = 8.6 * (1.0 - t) + 5.8 * t - 2.1 * math.sin(t * math.pi)
        left_edge.append((px - half_w, py))
        right_edge.append((px + half_w, py))
    ribbon = left_edge + list(reversed(right_edge))

    soft_shadow(canvas, ribbon, (255, 250, 236, 155), 4.2)

    sl = new_layer()
    sd = ImageDraw.Draw(sl, "RGBA")
    sd.polygon(sp(ribbon), fill=(255, 251, 240, 255))
    stroke_open(sd, center_pts, (255, 255, 255, 255), 5.6)
    stroke_closed(sd, ribbon, rgba(INK_SOFT, 85), 1.4)

    # Small glossy landing bead & subtle splash droplets
    sd.ellipse(sbox(ex - 14, ey - 6.5, ex + 14, ey + 7.5), fill=(255, 251, 240, 255))
    sd.ellipse(sbox(ex - 8.5, ey - 4.5, ex + 5.5, ey + 2), fill=(255, 255, 255, 255))
    for dx, dy, dr in [(-16, -9, 3.4), (15, -11, 3.0), (21, -3, 2.3), (-9, -18, 2.1)]:
        sd.ellipse(sbox(ex + dx - dr, ey + dy - dr, ex + dx + dr, ey + dy + dr), fill=rgba(FOAM, 240))
    composite(canvas, sl)


def draw_steam_and_atmosphere(canvas: Image.Image) -> None:
    steam = new_layer()
    sd = ImageDraw.Draw(steam, "RGBA")
    wisps = [
        cubic_bezier((412, 668), (382, 616), (446, 566), (416, 514), 28),
        cubic_bezier((676, 656), (712, 600), (656, 542), (696, 488), 28),
        cubic_bezier((716, 676), (748, 636), (722, 594), (744, 562), 24),
    ]
    for idx, wpts in enumerate(wisps):
        stroke_open(sd, wpts, (255, 248, 232, 82 if idx < 2 else 58), 11.0 if idx < 2 else 8.0)
    composite_blurred(canvas, steam, 5.5)

    motes = new_layer()
    md = ImageDraw.Draw(motes, "RGBA")
    for mx, my, mr, ma in [
        (106, 208, 3.4, 150),
        (168, 254, 2.6, 125),
        (864, 198, 3.8, 165),
        (912, 268, 2.5, 130),
        (792, 162, 2.8, 140),
        (146, 164, 2.4, 135),
        (652, 238, 2.6, 115),
    ]:
        md.ellipse(sbox(mx - mr, my - mr, mx + mr, my + mr), fill=(255, 236, 178, ma))
    composite_blurred(canvas, motes, 0.9)

    # Very subtle corner vignette to frame the warm central moment
    vig_small = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    px = vig_small.load()
    for y in range(64):
        ny = (y + 0.5) / 32.0 - 1.0
        for x in range(64):
            nx = (x + 0.5) / 32.0 - 1.0
            d = math.hypot(nx * 0.92, ny * 0.92)
            if d > 0.72:
                a = int(min(92, ((d - 0.72) / 0.62) ** 1.6 * 95))
                px[x, y] = (14, 18, 20, a)
    vig = vig_small.resize((CW, CW), RESAMPLE_BICUBIC)
    composite(canvas, vig)


# ---------------------------------------------------------------------------
# Main render pipeline
# ---------------------------------------------------------------------------
def render() -> Image.Image:
    canvas = Image.new("RGBA", (CW, CW), WALL_MID + (255,))

    draw_cafe_background(canvas)
    # Framing hanging brass pendant cafe lamps
    draw_pendant_lamp(canvas, 122, 26, w=118, h=76)
    draw_pendant_lamp(canvas, 898, 20, w=126, h=80)

    # Shiba body & head behind the counter
    draw_shiba_body(canvas)
    draw_shiba_head(canvas)

    # Wooden counter foreground plane
    draw_counter(canvas)

    # Scattered roasted coffee beans framing the cup
    draw_coffee_bean(canvas, 106, 868, size=31, angle=0.42)
    draw_coffee_bean(canvas, 182, 932, size=27, angle=-0.55)
    draw_coffee_bean(canvas, 166, 818, size=22, angle=1.12)
    draw_coffee_bean(canvas, 892, 916, size=30, angle=-0.38)
    draw_coffee_bean(canvas, 946, 852, size=24, angle=0.78)

    # Hero red ceramic cup, saucer & paw-print latte art
    draw_cup_and_latte_art(canvas)

    # Shiba's steadying left paw & pouring right arm + tilted steel pitcher
    draw_left_paw(canvas)
    spout_tip = draw_right_arm_and_pitcher(canvas)

    # Pouring milk stream & cozy steam finishing touches
    draw_milk_stream(canvas, spout_tip)
    draw_steam_and_atmosphere(canvas)

    return canvas.convert("RGB").resize((FINAL_SIZE, FINAL_SIZE), RESAMPLE_LANCZOS)


def main() -> None:
    img = render()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")
    img.save(out_path, "PNG", compress_level=6)
    try:
        os.chmod(out_path, 0o644)
    except OSError:
        pass


if __name__ == "__main__":
    main()
