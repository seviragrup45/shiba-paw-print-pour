#!/usr/bin/env python3
"""Paw Print Pour: a focused Shiba Inu barista pouring latte art.

Draws one square 1024x1024 picture to /output/entry.png (honours
MAKEFUN_OUTPUT_DIR, falls back to ./entry.png). Pure PIL, deterministic,
no external assets: every shape is drawn by this program.
"""
import math
import os

from PIL import Image, ImageDraw

S = 3  # supersample factor, downscaled at the end for clean edges
W = 1024 * S

TEAL = (16, 92, 96)
TEAL_D = (10, 64, 70)
TEAL_L = (28, 118, 120)
CREAM = (255, 241, 216)
ORANGE = (232, 126, 38)
ORANGE_D = (196, 94, 22)
ORANGE_L = (246, 160, 72)
PINK = (244, 138, 148)
INK = (43, 28, 18)
WHITE = (255, 255, 255)
APRON = (38, 92, 64)
APRON_D = (26, 68, 46)
STEEL = (196, 206, 214)
STEEL_D = (128, 142, 152)
STEEL_L = (232, 240, 244)
COFFEE = (84, 48, 24)
COFFEE_D = (62, 34, 16)
WOOD = (146, 92, 52)
WOOD_D = (116, 68, 38)
RED = (198, 52, 52)
GOLD = (244, 190, 84)
BLUE = (120, 200, 240)


def sc(v):
    return v * S


def box(x0, y0, x1, y1):
    return [sc(x0), sc(y0), sc(x1), sc(y1)]


def ell(d, x0, y0, x1, y1, fill, outline=None, width=0):
    d.ellipse(box(x0, y0, x1, y1), fill=fill, outline=outline,
              width=sc(width) if width else 1)


def poly(d, pts, fill, outline=None, width=0):
    p = [(sc(x), sc(y)) for x, y in pts]
    d.polygon(p, fill=fill)
    if outline:
        d.line(p + [p[0]], fill=outline, width=sc(width), joint="curve")


def line(d, pts, fill, width):
    d.line([(sc(x), sc(y)) for x, y in pts], fill=fill,
           width=sc(width), joint="curve")


def arc(d, x0, y0, x1, y1, a0, a1, fill, width):
    d.arc(box(x0, y0, x1, y1), a0, a1, fill=fill, width=sc(width))


def rrect(d, x0, y0, x1, y1, r, fill, outline=None, width=0):
    d.rounded_rectangle(box(x0, y0, x1, y1), radius=sc(r), fill=fill,
                        outline=outline, width=sc(width) if width else 1)


def heart(d, cx, cy, s, fill):
    ell(d, cx - s, cy - s * 0.7, cx, cy + s * 0.3, fill)
    ell(d, cx, cy - s * 0.7, cx + s, cy + s * 0.3, fill)
    poly(d, [(cx - s * 0.92, cy), (cx + s * 0.92, cy), (cx, cy + s * 1.15)], fill)


def bean(d, cx, cy, a):
    # coffee bean: rotated ellipse approximated with a polygon ring
    pts = []
    for i in range(24):
        t = i / 24 * 2 * math.pi
        x, y = 26 * math.cos(t), 17 * math.sin(t)
        pts.append((cx + x * math.cos(a) - y * math.sin(a),
                    cy + x * math.sin(a) + y * math.cos(a)))
    poly(d, pts, COFFEE_D)
    line(d, [(cx - 20 * math.cos(a), cy - 20 * math.sin(a)),
             (cx, cy),
             (cx + 20 * math.cos(a), cy + 20 * math.sin(a))], WOOD, 5)


def main():
    img = Image.new("RGB", (W, W), TEAL)
    d = ImageDraw.Draw(img, "RGBA")

    # ---- cafe wall: warm teal gradient bands + string lights ----
    for i in range(64):
        t = i / 63
        c = tuple(int(TEAL_L[k] + (TEAL_D[k] - TEAL_L[k]) * t) for k in range(3))
        d.rectangle([0, sc(i * 16), W, sc(i * 16 + 16)], fill=c)
    # soft glow behind the dog
    for r in range(420, 60, -60):
        ell(d, 400 - r, 360 - r, 400 + r, 360 + r, (255, 214, 140, 14))
    # string lights
    pts = [(x, 46 + 34 * math.sin(x / 1024 * math.pi * 2.2)) for x in range(-20, 1060, 20)]
    line(d, pts, (8, 44, 48), 4)
    for i, x in enumerate(range(40, 1024, 92)):
        y = 46 + 34 * math.sin(x / 1024 * math.pi * 2.2)
        ell(d, x - 26, y + 8, x + 26, y + 60, (255, 196, 92, 60))
        ell(d, x - 11, y + 16, x + 11, y + 44, GOLD)
        ell(d, x - 5, y + 20, x + 3, y + 32, CREAM)

    # ---- counter ----
    d.rectangle(box(0, 806, 1024, 1024), fill=WOOD)
    d.rectangle(box(0, 806, 1024, 838), fill=WOOD_D)
    for x in range(60, 1024, 150):
        line(d, [(x, 850), (x - 26, 1024)], WOOD_D, 5)

    # ---- body: shirt + apron (behind counter/cup) ----
    poly(d, [(238, 560), (566, 560), (640, 860), (170, 860)], CREAM)          # shirt
    poly(d, [(292, 596), (516, 596), (578, 880), (232, 880)], APRON)          # apron
    line(d, [(316, 596), (356, 512)], APRON_D, 26)                             # straps
    line(d, [(492, 596), (452, 512)], APRON_D, 26)
    line(d, [(292, 640), (516, 640)], APRON_D, 7)                              # apron top seam
    rrect(d, 348, 742, 462, 830, 14, APRON_D)                                  # pocket
    line(d, [(348, 766), (462, 766)], APRON, 6)
    # name tag with a paw
    rrect(d, 300, 656, 392, 712, 12, WHITE, outline=INK, width=4)
    ell(d, 330, 682, 362, 704, RED)
    for tx, ty in [(322, 668), (340, 660), (358, 668)]:
        ell(d, tx - 7, ty - 9, tx + 7, ty + 9, RED)
    line(d, [(404, 668), (404, 700)], CREAM, 6)

    # ---- ears ----
    poly(d, [(196, 268), (238, 58), (392, 176)], ORANGE, outline=ORANGE_D, width=6)
    poly(d, [(238, 226), (262, 112), (344, 182)], PINK)
    poly(d, [(452, 168), (596, 52), (636, 276)], ORANGE, outline=ORANGE_D, width=6)
    poly(d, [(500, 176), (580, 106), (602, 234)], PINK)

    # ---- head ----
    ell(d, 158, 128, 656, 612, ORANGE)
    ell(d, 196, 150, 470, 360, ORANGE_L)                                       # forehead light
    # cream cheeks + muzzle (Shiba urajiro)
    ell(d, 196, 356, 470, 606, CREAM)
    ell(d, 356, 356, 630, 606, CREAM)
    ell(d, 282, 386, 560, 606, CREAM)
    ell(d, 158, 128, 656, 612, None, outline=ORANGE_D, width=7)
    # cheek blush
    ell(d, 216, 452, 292, 496, (244, 150, 130, 150))
    ell(d, 522, 452, 598, 496, (244, 150, 130, 150))

    # ---- focused face, eyes locked down on the cup ----
    # brows angled in concentration
    line(d, [(252, 300), (356, 332)], INK, 17)
    line(d, [(556, 300), (462, 332)], INK, 17)
    # eyes: white, dark iris pushed down-right toward the pour
    for cx in (308, 508):
        ell(d, cx - 52, 330, cx + 52, 424, WHITE, outline=INK, width=6)
        ell(d, cx - 6, 356, cx + 50, 420, INK)
        ell(d, cx + 22, 364, cx + 40, 384, WHITE)
    # nose with a foam dot on it
    ell(d, 372, 448, 472, 522, INK)
    ell(d, 392, 458, 432, 484, (110, 84, 70))
    ell(d, 438, 438, 484, 478, WHITE)                                          # foam blob
    ell(d, 462, 462, 492, 490, WHITE)
    # mouth: small determined w + tongue tip poking out the side
    arc(d, 356, 500, 424, 562, 20, 160, INK, 8)
    arc(d, 420, 500, 488, 562, 20, 160, INK, 8)
    poly(d, [(472, 536), (524, 548), (516, 600), (478, 588)], PINK, outline=INK, width=5)
    line(d, [(498, 552), (496, 588)], (214, 96, 110), 5)
    # sweat drop of concentration
    poly(d, [(668, 196), (642, 258), (694, 258)], BLUE)
    ell(d, 640, 238, 696, 292, BLUE)
    ell(d, 654, 248, 672, 272, WHITE)

    # ---- right arm + paw gripping the pitcher handle ----
    line(d, [(540, 640), (700, 540)], ORANGE, 86)
    line(d, [(540, 640), (700, 540)], ORANGE_L, 58)

    # ---- steel milk pitcher, tilted, spout down-left ----
    arc(d, 806, 392, 962, 580, -72, 96, STEEL_D, 30)                           # handle
    poly(d, [(664, 470), (724, 372), (884, 404), (862, 618), (700, 600)],
         STEEL, outline=STEEL_D, width=7)                                      # body
    poly(d, [(664, 470), (724, 372), (782, 384), (726, 596), (700, 600)], STEEL_L)
    ell(d, 712, 356, 896, 424, STEEL_D)                                        # rim
    ell(d, 730, 366, 878, 414, WHITE)                                          # milk surface
    poly(d, [(664, 470), (626, 512), (688, 534)], STEEL, outline=STEEL_D, width=6)  # spout
    # paw over the handle
    ell(d, 806, 452, 916, 556, ORANGE, outline=ORANGE_D, width=6)
    for tx in (836, 866, 894):
        line(d, [(tx, 470), (tx - 4, 512)], ORANGE_D, 6)
    ell(d, 820, 516, 902, 560, CREAM)

    # ---- milk stream: thin, steady, into the middle of the cup ----
    line(d, [(648, 520), (646, 610), (644, 712)], WHITE, 13)
    line(d, [(648, 520), (646, 610), (644, 712)], CREAM, 6)
    ell(d, 628, 700, 662, 728, WHITE)

    # ---- giant ceramic cup in the foreground ----
    ell(d, 318, 896, 962, 1006, (238, 226, 204))                               # saucer
    ell(d, 318, 896, 962, 1006, None, outline=(196, 178, 148), width=6)
    ell(d, 392, 916, 888, 986, (222, 206, 178))
    arc(d, 838, 736, 986, 902, -78, 84, RED, 34)                               # cup handle
    poly(d, [(376, 742), (904, 742), (856, 934), (424, 934)], RED)             # cup body
    ell(d, 424, 884, 856, 964, RED)
    poly(d, [(376, 742), (520, 742), (500, 934), (424, 934)], (222, 84, 84))   # sheen
    ell(d, 362, 682, 918, 806, WHITE, outline=(214, 196, 170), width=6)        # rim
    ell(d, 394, 696, 886, 792, COFFEE)                                         # coffee
    ell(d, 430, 704, 700, 756, COFFEE_D)
    # latte art: a big cream paw print, his own signature
    ell(d, 566, 722, 716, 786, CREAM)
    for tx, ty, rx, ry in [(528, 712, 34, 20), (596, 700, 36, 21),
                           (668, 700, 36, 21), (734, 712, 34, 20)]:
        ell(d, tx - rx, ty - ry, tx + rx, ty + ry, CREAM)
    heart(d, 640, 742, 17, COFFEE)                                             # tiny heart cut into the pad

    # left paw steadying the saucer
    ell(d, 268, 856, 404, 946, ORANGE, outline=ORANGE_D, width=6)
    for tx in (304, 338, 370):
        line(d, [(tx, 872), (tx - 2, 910)], ORANGE_D, 6)
    ell(d, 292, 904, 384, 944, CREAM)

    # ---- steam hearts + beans on the counter ----
    heart(d, 470, 624, 26, (255, 255, 255, 210))
    heart(d, 540, 566, 18, (255, 255, 255, 170))
    bean(d, 120, 902, 0.5)
    bean(d, 176, 948, -0.4)
    bean(d, 946, 962, 0.9)

    out = img.resize((1024, 1024), Image.LANCZOS)
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "entry.png")
        out.save(path, "PNG")
    except OSError:
        out.save("entry.png", "PNG")


if __name__ == "__main__":
    main()
