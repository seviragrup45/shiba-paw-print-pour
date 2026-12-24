#!/usr/bin/env python3
"""Paw Print Pour — Shiba Inu Barista Latte Art (pure Python stdlib renderer).

Zero third-party imports: renders a 2x supersampled 2048x2048 RGB scene into a
bytearray framebuffer using a custom scanline rasterizer with exact interval
clipping and C-speed bytes.translate alpha blending, box-downsamples to
1024x1024, and encodes an 8-bit RGB PNG with struct/zlib/binascii.

Honours MAKEFUN_OUTPUT_DIR (defaults to /output) and writes entry.png.
Deterministic, no randomness, no network access, no external assets.
"""
from __future__ import annotations

import binascii
import math
import os
import struct
import zlib
from operator import add
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Canvas & palette
# ---------------------------------------------------------------------------
FINAL_SIZE = 1024
SCALE = 2
CW = FINAL_SIZE * SCALE  # 2048x2048 working framebuffer

Point = Tuple[float, float]
RGB = Tuple[int, int, int]
SpanMap = Dict[int, List[Tuple[int, int]]]

# Warm cozy cafe palette
WALL_TOP: RGB = (14, 54, 58)
WALL_MID: RGB = (28, 92, 94)
WALL_BOT: RGB = (16, 52, 56)
WAINSCOT: RGB = (38, 44, 42)
WAINSCOT_HI: RGB = (56, 54, 46)

LAMP_BRASS: RGB = (206, 152, 68)
LAMP_SHADE: RGB = (38, 62, 58)
LAMP_SHADE_HI: RGB = (64, 96, 88)
LAMP_BULB: RGB = (255, 240, 196)
LAMP_GLOW_INNER: RGB = (255, 224, 152)

WOOD_LIGHT: RGB = (168, 108, 60)
WOOD_MID: RGB = (132, 78, 42)
WOOD_DARK: RGB = (86, 48, 24)
WOOD_EDGE: RGB = (62, 34, 16)

INK: RGB = (44, 24, 16)
INK_SOFT: RGB = (74, 42, 26)

FUR_HI: RGB = (249, 166, 78)
FUR_BASE: RGB = (232, 126, 36)
FUR_MID: RGB = (204, 94, 22)
FUR_DARK: RGB = (166, 70, 16)
CREAM: RGB = (255, 242, 218)
CREAM_SHADE: RGB = (230, 206, 174)
PINK_EAR: RGB = (238, 146, 142)
PINK_EAR_D: RGB = (206, 104, 108)
TONGUE: RGB = (236, 118, 128)
TONGUE_D: RGB = (194, 78, 92)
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

COFFEE_DARK: RGB = (58, 28, 12)
COFFEE_MID: RGB = (118, 62, 26)
COFFEE_CREMA: RGB = (158, 90, 42)
FOAM: RGB = (255, 250, 238)
FOAM_WARM: RGB = (244, 224, 192)
WHITE: RGB = (255, 255, 255)


# ---------------------------------------------------------------------------
# Color & curve geometry helpers
# ---------------------------------------------------------------------------
def lerp_color(c0: RGB, c1: RGB, t: float) -> RGB:
    t = max(0.0, min(1.0, t))
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
    )


def blend_rgb(bg: RGB, fg: RGB, alpha: float) -> RGB:
    inv = 1.0 - alpha
    return (
        int(round(bg[0] * inv + fg[0] * alpha)),
        int(round(bg[1] * inv + fg[1] * alpha)),
        int(round(bg[2] * inv + fg[2] * alpha)),
    )


def quad_bezier(p0: Point, p1: Point, p2: Point, steps: int = 28) -> List[Point]:
    out: List[Point] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        out.append((
            mt * mt * p0[0] + 2.0 * mt * t * p1[0] + t * t * p2[0],
            mt * mt * p0[1] + 2.0 * mt * t * p1[1] + t * t * p2[1],
        ))
    return out


def cubic_bezier(
    p0: Point, p1: Point, p2: Point, p3: Point, steps: int = 32
) -> List[Point]:
    out: List[Point] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        mt2 = mt * mt
        t2 = t * t
        out.append((
            mt2 * mt * p0[0] + 3.0 * mt2 * t * p1[0] + 3.0 * mt * t2 * p2[0] + t2 * t * p3[0],
            mt2 * mt * p0[1] + 3.0 * mt2 * t * p1[1] + 3.0 * mt * t2 * p2[1] + t2 * t * p3[1],
        ))
    return out


def catmull_rom_closed(pts: Sequence[Point], segs: int = 12) -> List[Point]:
    n = len(pts)
    out: List[Point] = []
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
                2.0 * p1[0]
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                2.0 * p1[1]
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    return out


def rot_pt(x: float, y: float, cx: float, cy: float, angle: float) -> Point:
    ca, sa = math.cos(angle), math.sin(angle)
    dx, dy = x - cx, y - cy
    return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)


def ellipse_poly(
    cx: float, cy: float, rx: float, ry: float, angle: float = 0.0, steps: int = 44
) -> List[Point]:
    ca, sa = math.cos(angle), math.sin(angle)
    pts: List[Point] = []
    two_pi = 2.0 * math.pi
    for i in range(steps):
        a = (i / steps) * two_pi
        lx, ly = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    return pts


def rrect_poly(
    x0: float, y0: float, x1: float, y1: float, r: float, corner_steps: int = 8
) -> List[Point]:
    r = min(r, (x1 - x0) * 0.5, (y1 - y0) * 0.5)
    pts: List[Point] = []
    corners = [
        (x1 - r, y0 + r, -0.5 * math.pi, 0.0),
        (x1 - r, y1 - r, 0.0, 0.5 * math.pi),
        (x0 + r, y1 - r, 0.5 * math.pi, math.pi),
        (x0 + r, y0 + r, math.pi, 1.5 * math.pi),
    ]
    for cx, cy, a0, a1 in corners:
        for i in range(corner_steps + 1):
            a = a0 + (a1 - a0) * (i / corner_steps)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def heart_poly(
    cx: float, cy: float, sx: float, sy: float, angle: float = 0.0, steps: int = 56
) -> List[Point]:
    ca, sa = math.cos(angle), math.sin(angle)
    pts: List[Point] = []
    two_pi = 2.0 * math.pi
    for i in range(steps):
        t = (i / steps) * two_pi
        lx = (math.sin(t) ** 3) * sx
        ly = -(
            13.0 * math.cos(t)
            - 5.0 * math.cos(2.0 * t)
            - 2.0 * math.cos(3.0 * t)
            - math.cos(4.0 * t)
        ) / 16.0 * sy
        pts.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    return pts


def poly_spans(pts: Sequence[Point], scale: int = SCALE, h: int = CW) -> SpanMap:
    """Even-odd scanline rasterizer returning clipped [x0, x1) spans per row."""
    n = len(pts)
    if n < 3:
        return {}
    spts = [(x * scale, y * scale) for x, y in pts]
    ys = [p[1] for p in spts]
    y_min = max(0, int(math.floor(min(ys))))
    y_max = min(h - 1, int(math.ceil(max(ys))))
    if y_max < y_min:
        return {}

    edges: List[Tuple[float, float, float, float]] = []
    for i in range(n):
        x0, y0 = spts[i]
        x1, y1 = spts[(i + 1) % n]
        if y0 == y1:
            continue
        if y0 > y1:
            x0, y0, x1, y1 = x1, y1, x0, y0
        inv_m = (x1 - x0) / (y1 - y0)
        edges.append((y0, y1, x0, inv_m))

    spans: SpanMap = {}
    for y in range(y_min, y_max + 1):
        yc = y + 0.5
        xs: List[float] = []
        for y0, y1, x0, inv_m in edges:
            if y0 <= yc < y1:
                xs.append(x0 + (yc - y0) * inv_m)
        if len(xs) >= 2:
            xs.sort()
            row: List[Tuple[int, int]] = []
            for k in range(0, len(xs) - 1, 2):
                a = max(0, int(round(xs[k])))
                b = min(CW, int(round(xs[k + 1])))
                if b > a:
                    row.append((a, b))
            if row:
                spans[y] = row
    return spans


def intersect_span(x0: int, x1: int, clip_row: Sequence[Tuple[int, int]]) -> List[Tuple[int, int]]:
    out: List[Tuple[int, int]] = []
    for c0, c1 in clip_row:
        a = x0 if x0 > c0 else c0
        b = x1 if x1 < c1 else c1
        if b > a:
            out.append((a, b))
    return out


# ---------------------------------------------------------------------------
# Fast RGB bytearray framebuffer
# ---------------------------------------------------------------------------
class Framebuffer:
    def __init__(self, size: int = CW, bg: RGB = WALL_MID) -> None:
        self.w = size
        self.h = size
        self.stride = size * 3
        self.buf = bytearray(bytes(bg) * (size * size))
        self._lut_cache: Dict[Tuple[RGB, int], Tuple[bytes, bytes, bytes]] = {}

    def _luts(self, color: RGB, alpha: int) -> Tuple[bytes, bytes, bytes]:
        key = (color, alpha)
        cached = self._lut_cache.get(key)
        if cached is not None:
            return cached
        inv = 255 - alpha
        cr, cg, cb = color
        lr = bytes((v * inv + cr * alpha + 127) // 255 for v in range(256))
        lg = bytes((v * inv + cg * alpha + 127) // 255 for v in range(256))
        lb = bytes((v * inv + cb * alpha + 127) // 255 for v in range(256))
        res = (lr, lg, lb)
        self._lut_cache[key] = res
        return res

    def _put_span(self, y: int, x0: int, x1: int, cbytes: bytes) -> None:
        row_off = y * self.stride
        i0 = row_off + x0 * 3
        i1 = row_off + x1 * 3
        self.buf[i0:i1] = cbytes * (x1 - x0)

    def _blend_span(
        self, y: int, x0: int, x1: int, lr: bytes, lg: bytes, lb: bytes
    ) -> None:
        buf = self.buf
        row_off = y * self.stride
        i0 = row_off + x0 * 3
        i1 = row_off + x1 * 3
        buf[i0:i1:3] = buf[i0:i1:3].translate(lr)
        buf[i0 + 1:i1:3] = buf[i0 + 1:i1:3].translate(lg)
        buf[i0 + 2:i1:3] = buf[i0 + 2:i1:3].translate(lb)

    def fill_rect(self, x0: float, y0: float, x1: float, y1: float, color: RGB) -> None:
        ix0 = max(0, int(round(x0 * SCALE)))
        iy0 = max(0, int(round(y0 * SCALE)))
        ix1 = min(self.w, int(round(x1 * SCALE)))
        iy1 = min(self.h, int(round(y1 * SCALE)))
        if ix1 <= ix0 or iy1 <= iy0:
            return
        row_bytes = bytes(color) * (ix1 - ix0)
        stride = self.stride
        i0_rel = ix0 * 3
        i1_rel = ix1 * 3
        buf = self.buf
        for y in range(iy0, iy1):
            off = y * stride
            buf[off + i0_rel:off + i1_rel] = row_bytes

    def vertical_gradient(
        self, y_start: float, y_end: float, stops: Sequence[Tuple[float, RGB]]
    ) -> None:
        iy0 = max(0, int(round(y_start * SCALE)))
        iy1 = min(self.h, int(round(y_end * SCALE)))
        span = max(1, iy1 - iy0 - 1)
        stride = self.stride
        w = self.w
        buf = self.buf
        for y in range(iy0, iy1):
            t = (y - iy0) / span
            col = stops[-1][1]
            for i in range(len(stops) - 1):
                t0, c0 = stops[i]
                t1, c1 = stops[i + 1]
                if t0 <= t <= t1:
                    col = lerp_color(c0, c1, (t - t0) / max(1e-6, t1 - t0))
                    break
            off = y * stride
            buf[off:off + stride] = bytes(col) * w

    def fill_spans(
        self,
        spans: SpanMap,
        color: RGB,
        alpha: int = 255,
        clip: Optional[SpanMap] = None,
    ) -> None:
        if alpha <= 0 or not spans:
            return
        if alpha >= 255:
            cb = bytes(color)
            if clip is None:
                for y, row in spans.items():
                    for x0, x1 in row:
                        self._put_span(y, x0, x1, cb)
            else:
                for y, row in spans.items():
                    crow = clip.get(y)
                    if not crow:
                        continue
                    for x0, x1 in row:
                        for a, b in intersect_span(x0, x1, crow):
                            self._put_span(y, a, b, cb)
        else:
            lr, lg, lb = self._luts(color, alpha)
            if clip is None:
                for y, row in spans.items():
                    for x0, x1 in row:
                        self._blend_span(y, x0, x1, lr, lg, lb)
            else:
                for y, row in spans.items():
                    crow = clip.get(y)
                    if not crow:
                        continue
                    for x0, x1 in row:
                        for a, b in intersect_span(x0, x1, crow):
                            self._blend_span(y, a, b, lr, lg, lb)

    def fill_poly(
        self,
        pts: Sequence[Point],
        color: RGB,
        alpha: int = 255,
        clip: Optional[SpanMap] = None,
        outline: Optional[RGB] = None,
        outline_w: float = 0.0,
    ) -> SpanMap:
        if outline is not None and outline_w > 0.0:
            self.stroke_closed(pts, outline, outline_w + 1.0, clip=clip)
        spans = poly_spans(pts)
        self.fill_spans(spans, color, alpha=alpha, clip=clip)
        return spans

    def fill_ellipse(
        self,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        color: RGB,
        angle: float = 0.0,
        alpha: int = 255,
        clip: Optional[SpanMap] = None,
        steps: int = 44,
    ) -> SpanMap:
        if angle == 0.0:
            # Fast analytical ellipse spans (zero trig per row!)
            scx = cx * SCALE
            scy = cy * SCALE
            srx = rx * SCALE
            sry = ry * SCALE
            if srx <= 0.0 or sry <= 0.0:
                return {}
            y0 = max(0, int(math.floor(scy - sry)))
            y1 = min(self.h - 1, int(math.ceil(scy + sry)))
            spans: SpanMap = {}
            inv_ry2 = 1.0 / (sry * sry)
            for y in range(y0, y1 + 1):
                dy = (y + 0.5) - scy
                inside = 1.0 - (dy * dy) * inv_ry2
                if inside > 0.0:
                    hw = srx * math.sqrt(inside)
                    a = max(0, int(round(scx - hw)))
                    b = min(self.w, int(round(scx + hw)))
                    if b > a:
                        spans[y] = [(a, b)]
            self.fill_spans(spans, color, alpha=alpha, clip=clip)
            return spans
        pts = ellipse_poly(cx, cy, rx, ry, angle=angle, steps=steps)
        return self.fill_poly(pts, color, alpha=alpha, clip=clip)

    def fill_rrect(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        r: float,
        color: RGB,
        alpha: int = 255,
        clip: Optional[SpanMap] = None,
        outline: Optional[RGB] = None,
        outline_w: float = 0.0,
    ) -> SpanMap:
        pts = rrect_poly(x0, y0, x1, y1, r)
        return self.fill_poly(pts, color, alpha=alpha, clip=clip, outline=outline, outline_w=outline_w)

    def stroke_open(
        self,
        pts: Sequence[Point],
        color: RGB,
        width: float,
        alpha: int = 255,
        clip: Optional[SpanMap] = None,
        round_caps: bool = True,
    ) -> None:
        if len(pts) < 2 or width <= 0.0:
            return
        hw = width * 0.5
        # Build ribbon segments cleanly so self-bending curves never invert
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            dx, dy = x1 - x0, y1 - y0
            ln = math.hypot(dx, dy)
            if ln < 1e-6:
                continue
            nx, ny = -dy / ln * hw, dx / ln * hw
            quad = [
                (x0 + nx, y0 + ny),
                (x1 + nx, y1 + ny),
                (x1 - nx, y1 - ny),
                (x0 - nx, y0 - ny),
            ]
            self.fill_spans(poly_spans(quad), color, alpha=alpha, clip=clip)
            if round_caps or i > 0:
                self.fill_ellipse(x0, y0, hw, hw, color, alpha=alpha, clip=clip)
        if round_caps:
            lx, ly = pts[-1]
            self.fill_ellipse(lx, ly, hw, hw, color, alpha=alpha, clip=clip)

    def stroke_closed(
        self,
        pts: Sequence[Point],
        color: RGB,
        width: float,
        alpha: int = 255,
        clip: Optional[SpanMap] = None,
    ) -> None:
        if len(pts) < 3 or width <= 0.0:
            return
        self.stroke_open(list(pts) + [pts[0]], color, width, alpha=alpha, clip=clip, round_caps=False)

    def stroke_ribbon_alpha(
        self,
        pts: Sequence[Point],
        color: RGB,
        width: float,
        alpha: int = 255,
        clip: Optional[SpanMap] = None,
        taper: bool = False,
    ) -> None:
        """Single smooth ribbon polygon for uniform translucent strokes (no joint beading)."""
        n = len(pts)
        if n < 2 or width <= 0.0:
            return
        left: List[Point] = []
        right: List[Point] = []
        hw0 = width * 0.5
        for i in range(n):
            if i == 0:
                dx, dy = pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]
            elif i == n - 1:
                dx, dy = pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1]
            else:
                dx, dy = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
            ln = math.hypot(dx, dy)
            if ln < 1e-6:
                continue
            nx, ny = -dy / ln, dx / ln
            t = i / max(1, n - 1)
            hw = hw0 * (0.25 + 0.75 * math.sin(t * math.pi)) if taper else hw0
            left.append((pts[i][0] + nx * hw, pts[i][1] + ny * hw))
            right.append((pts[i][0] - nx * hw, pts[i][1] - ny * hw))
        if len(left) >= 2:
            self.fill_spans(poly_spans(left + list(reversed(right))), color, alpha=alpha, clip=clip)

    def dashed_open(
        self,
        pts: Sequence[Point],
        color: RGB,
        width: float,
        dash: float = 10.0,
        gap: float = 8.0,
        clip: Optional[SpanMap] = None,
    ) -> None:
        if len(pts) < 2:
            return
        accum = 0.0
        drawing = True
        seg: List[Point] = [pts[0]]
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
                    seg.append((nx, ny))
                accum += step
                pos += step
                if accum >= limit - 1e-6:
                    if drawing and len(seg) >= 2:
                        self.stroke_open(seg, color, width, clip=clip, round_caps=True)
                    drawing = not drawing
                    accum = 0.0
                    seg = [(nx, ny)] if drawing else []
        if drawing and len(seg) >= 2:
            self.stroke_open(seg, color, width, clip=clip, round_caps=True)

    def radial_glow(
        self,
        cx: float,
        cy: float,
        rx: float,
        ry: float,
        color: RGB,
        peak_alpha: int,
        rings: int = 12,
        clip: Optional[SpanMap] = None,
    ) -> None:
        step_a = max(1, int(round(peak_alpha / max(1, rings))))
        for i in range(rings, 0, -1):
            frac = i / rings
            self.fill_ellipse(
                cx, cy, rx * frac, ry * frac, color, alpha=step_a, clip=clip
            )

    def downsample_2x(self) -> bytes:
        """Exact unbiased 2x2 box filter 2048x2048 -> 1024x1024 via bytes.translate."""
        out_w = FINAL_SIZE
        stride = self.stride
        out_stride = out_w * 3
        buf = self.buf
        # Zero-bias rounded division tables: (255+0)//4+(255+1)//4+(255+2)//4+(255+3)//4 == 255
        t0 = bytes(i >> 2 for i in range(256))
        t1 = bytes((i + 1) >> 2 for i in range(256))
        t2 = bytes((i + 2) >> 2 for i in range(256))
        t3 = bytes((i + 3) >> 2 for i in range(256))
        out = bytearray(out_w * out_stride)
        for y in range(out_w):
            o0 = (y * 2) * stride
            o1 = o0 + stride
            r0 = buf[o0:o0 + stride]
            r1 = buf[o1:o1 + stride]
            di = y * out_stride
            for ch in range(3):
                a = r0[ch::6].translate(t0)
                b = r0[ch + 3::6].translate(t1)
                c = r1[ch::6].translate(t2)
                d = r1[ch + 3::6].translate(t3)
                out[di + ch:di + out_stride:3] = bytes(
                    map(add, map(add, a, b), map(add, c, d))
                )
        return bytes(out)


# ---------------------------------------------------------------------------
# Pure-stdlib PNG encoder (8-bit RGB)
# ---------------------------------------------------------------------------
def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = binascii.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def write_png(path: str, width: int, height: int, rgb: bytes) -> None:
    row_bytes = width * 3
    raw = bytearray(height * (row_bytes + 1))
    dst_stride = row_bytes + 1
    for y in range(height):
        src = y * row_bytes
        dst = y * dst_stride
        raw[dst] = 0  # filter type None
        raw[dst + 1:dst + dst_stride] = rgb[src:src + row_bytes]
    compressed = zlib.compress(raw, level=6)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", compressed)
        + _png_chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(png)


# ---------------------------------------------------------------------------
# Scene layers — Paw Print Pour
# ---------------------------------------------------------------------------
def draw_cafe_background(fb: Framebuffer) -> None:
    fb.vertical_gradient(
        0,
        610,
        [
            (0.0, WALL_TOP),
            (0.45, WALL_MID),
            (1.0, WALL_BOT),
        ],
    )
    # Warm golden amber aura behind the Shiba so orange fur pops immediately
    fb.radial_glow(390, 320, 440, 390, (255, 206, 132), peak_alpha=68, rings=16)
    fb.radial_glow(730, 380, 290, 270, (255, 198, 118), peak_alpha=38, rings=10)

    # Soft wainscoted wall panels
    for x in range(-20, 1060, 128):
        fb.fill_rect(x + 8, 326, x + 100, 602, (20, 66, 68))
        fb.stroke_closed(
            [(x, 320), (x + 108, 320), (x + 108, 606), (x, 606)],
            (14, 46, 48),
            2.6,
        )

    # Left wooden shelf with jar & mug silhouette
    fb.fill_rrect(-10, 378, 178, 396, 5, WAINSCOT)
    fb.fill_rrect(-10, 376, 178, 383, 3, WAINSCOT_HI)
    fb.fill_rrect(26, 306, 82, 378, 10, (98, 78, 58))
    fb.fill_rrect(32, 298, 76, 310, 4, (74, 58, 44))
    fb.fill_rrect(104, 336, 148, 378, 8, (144, 140, 128))

    # Right framed chalkboard menu with subtle chalk cup & lines
    fb.fill_rrect(762, 176, 982, 392, 12, (60, 46, 36))
    fb.fill_rrect(774, 188, 970, 380, 6, (26, 44, 42))
    fb.fill_rrect(804, 220, 886, 228, 4, (132, 134, 120))
    fb.fill_rrect(804, 250, 912, 256, 3, (108, 114, 104))
    fb.fill_rrect(804, 272, 892, 278, 3, (96, 104, 96))
    fb.fill_rrect(804, 294, 920, 300, 3, (96, 104, 96))
    fb.stroke_closed(ellipse_poly(873, 339, 36, 17, steps=32), (96, 104, 96), 2.8)

    # Soft golden bokeh orbs for cozy cafe depth
    for bx, by, br, ba in [
        (82, 218, 32, 36),
        (254, 182, 20, 26),
        (684, 152, 26, 32),
        (938, 420, 34, 28),
        (114, 488, 24, 30),
        (718, 258, 18, 26),
    ]:
        fb.radial_glow(bx, by, br, br, (255, 220, 146), peak_alpha=ba, rings=5)

    # Draped fairy string lights with warm halos
    string_pts = quad_bezier((-24, 34), (490, 108), (1048, 26), steps=44)
    fb.stroke_open(string_pts, (14, 38, 40), 3.0)
    for idx in (4, 9, 15, 22, 29, 36, 42):
        lx, ly = string_pts[idx]
        fb.radial_glow(lx, ly + 8, 30, 30, (255, 204, 108), peak_alpha=68, rings=6)
        fb.fill_ellipse(lx, ly + 8, 6.2, 6.8, LAMP_BULB, steps=20)


def draw_pendant_lamp(fb: Framebuffer, cx: float, shade_y: float, w: float, h: float) -> None:
    # Warm conical light beam falling downward & radial bulb halo
    cone_pts = [
        (cx - w * 0.42, shade_y + h - 4),
        (cx + w * 0.42, shade_y + h - 4),
        (cx + w * 2.05, shade_y + h + 300),
        (cx - w * 2.05, shade_y + h + 300),
    ]
    fb.fill_poly(cone_pts, (255, 214, 134), alpha=20)
    fb.radial_glow(cx, shade_y + h + 6, w * 1.45, w * 1.15, (255, 210, 120), peak_alpha=92, rings=10)

    # Hanging cord & brass socket cap
    fb.stroke_open([(cx, -10), (cx, shade_y - h * 0.24)], (24, 20, 18), 5.0)
    fb.fill_rrect(
        cx - w * 0.14, shade_y - h * 0.28, cx + w * 0.14, shade_y + 4, 6,
        LAMP_BRASS, outline=INK, outline_w=3.2,
    )
    # Dome shade (clean clipped brass rim so nothing protrudes past the curve)
    shade_pts = (
        cubic_bezier(
            (cx - w * 0.52, shade_y + h),
            (cx - w * 0.44, shade_y + h * 0.12),
            (cx - w * 0.18, shade_y - 4),
            (cx, shade_y - 4),
            steps=20,
        )
        + cubic_bezier(
            (cx, shade_y - 4),
            (cx + w * 0.18, shade_y - 4),
            (cx + w * 0.44, shade_y + h * 0.12),
            (cx + w * 0.52, shade_y + h),
            steps=20,
        )[1:]
    )
    clip = fb.fill_poly(shade_pts, LAMP_SHADE, outline=INK, outline_w=3.6)
    fb.fill_poly(
        [
            (cx - w * 0.44, shade_y + h),
            (cx - w * 0.28, shade_y + h * 0.05),
            (cx - w * 0.06, shade_y - 4),
            (cx - w * 0.16, shade_y + h),
        ],
        LAMP_SHADE_HI,
        alpha=175,
        clip=clip,
    )
    fb.fill_rrect(cx - w * 0.53, shade_y + h - 10, cx + w * 0.53, shade_y + h + 4, 4, LAMP_BRASS, clip=clip)
    fb.stroke_closed(shade_pts, INK, 3.2)
    # Glowing underside opening + bulb
    fb.fill_ellipse(cx, shade_y + h + 2, w * 0.50, 11.5, LAMP_GLOW_INNER)
    fb.stroke_closed(ellipse_poly(cx, shade_y + h + 2, w * 0.50, 11.5, steps=36), INK, 2.8)
    fb.fill_ellipse(cx, shade_y + h + 8, w * 0.17, 13.0, LAMP_BULB)


def draw_shiba_body(fb: Framebuffer) -> None:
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
        segs=12,
    )
    sclip = fb.fill_poly(shirt_pts, SHIRT, outline=INK, outline_w=5.0)
    fb.fill_poly([(444, 466), (576, 478), (580, 628), (470, 628)], SHIRT_SHADE, alpha=155, clip=sclip)
    fb.stroke_open(quad_bezier((294, 468), (378, 514), (458, 470)), SHIRT_SHADE, 10.5, clip=sclip)
    fb.stroke_closed(shirt_pts, INK, 4.4)

    # Apron straps
    for pts_s in [
        [(270, 468), (294, 464), (316, 524), (288, 528)],
        [(460, 466), (484, 470), (470, 528), (442, 524)],
    ]:
        fb.fill_poly(pts_s, APRON_DARK, outline=INK, outline_w=4.2)

    # Dark green barista apron bib
    apron_pts = catmull_rom_closed(
        [(256, 512), (378, 516), (494, 514), (516, 626), (226, 626)],
        segs=10,
    )
    aclip = fb.fill_poly(apron_pts, APRON, outline=INK, outline_w=4.8)
    fb.fill_poly([(218, 506), (356, 506), (344, 636), (210, 636)], APRON_HI, alpha=110, clip=aclip)
    fb.fill_poly([(430, 506), (532, 506), (538, 636), (454, 636)], APRON_DARK, alpha=132, clip=aclip)
    # Soft chin drop shadow cast by Shiba head onto upper apron bib
    fb.radial_glow(372, 486, 128, 48, (10, 32, 22), peak_alpha=115, rings=6, clip=aclip)

    # Brass grommets & gold dashed topstitching
    for gx, gy in [(292, 526), (456, 526)]:
        fb.fill_ellipse(gx, gy, 10.5, 10.5, INK)
        fb.fill_ellipse(gx, gy, 8.2, 8.2, BRASS)
        fb.fill_ellipse(gx, gy, 3.6, 3.6, APRON_DARK)
    fb.dashed_open([(256, 532), (492, 532)], STITCH, 2.8, dash=9, gap=7, clip=aclip)
    fb.dashed_open([(248, 540), (232, 622)], STITCH, 2.6, dash=9, gap=7, clip=aclip)
    fb.dashed_open([(484, 540), (504, 622)], STITCH, 2.6, dash=9, gap=7, clip=aclip)
    fb.stroke_closed(apron_pts, INK, 4.0)

    # Cream barista name tag with red paw icon
    fb.fill_rrect(264, 548, 358, 602, 10, (12, 34, 24), alpha=125)
    tclip = fb.fill_rrect(260, 542, 354, 596, 10, CERAMIC, outline=INK, outline_w=4.0)
    fb.fill_rrect(264, 582, 350, 592, 4, CUP_RED, clip=tclip)
    px, py = 287.0, 565.0
    fb.fill_ellipse(px, py + 3, 10.0, 8.0, CUP_RED, clip=tclip)
    for tx, ty in [(-11, -9), (-4, -14), (4, -14), (11, -9)]:
        fb.fill_ellipse(px + tx, py + ty, 4.2, 5.2, CUP_RED, clip=tclip)
    fb.fill_rrect(308, 557, 342, 564, 3, INK, clip=tclip)
    fb.fill_rrect(308, 570, 334, 576, 3, INK_SOFT, alpha=170, clip=tclip)


def draw_shiba_ear(
    fb: Framebuffer,
    outer_pts: Sequence[Point],
    inner_pts: Sequence[Point],
    tuft_pts: Sequence[Point],
    flip: bool = False,
) -> None:
    eclip = fb.fill_poly(outer_pts, FUR_BASE, outline=INK, outline_w=5.8)
    edge_pts = outer_pts[:14] if not flip else outer_pts[12:]
    fb.stroke_open(edge_pts, FUR_HI, 13.0, alpha=185, clip=eclip)
    fb.fill_poly(inner_pts, PINK_EAR, clip=eclip)
    ix0 = sum(p[0] for p in inner_pts) / len(inner_pts)
    iy0 = sum(p[1] for p in inner_pts) / len(inner_pts)
    deep_inner = [(ix0 + (x - ix0) * 0.62, iy0 + (y - iy0) * 0.66 - 6) for x, y in inner_pts]
    fb.fill_poly(deep_inner, PINK_EAR_D, alpha=160, clip=eclip)
    fb.fill_poly(tuft_pts, CREAM, clip=eclip)
    fb.stroke_closed(outer_pts, INK, 4.8)


def draw_shiba_head(fb: Framebuffer) -> None:
    # Upright Shiba triangle ears
    left_outer = (
        cubic_bezier((174, 260), (160, 178), (166, 98), (192, 62), 18)
        + cubic_bezier((192, 62), (242, 82), (294, 128), (324, 184), 18)[1:]
        + [(246, 268)]
    )
    left_inner = (
        cubic_bezier((202, 238), (194, 178), (196, 122), (208, 96), 12)
        + cubic_bezier((208, 96), (246, 118), (278, 152), (296, 198), 12)[1:]
        + [(244, 242)]
    )
    left_tuft = catmull_rom_closed(
        [(204, 238), (222, 188), (238, 206), (254, 176), (272, 212), (296, 206), (244, 250)],
        segs=6,
    )
    draw_shiba_ear(fb, left_outer, left_inner, left_tuft, flip=False)

    right_outer = (
        cubic_bezier((432, 184), (470, 122), (528, 76), (576, 62), 18)
        + cubic_bezier((576, 62), (602, 102), (604, 188), (586, 268), 18)[1:]
        + [(516, 272)]
    )
    right_inner = (
        cubic_bezier((464, 198), (492, 146), (532, 112), (562, 98), 12)
        + cubic_bezier((562, 98), (574, 134), (572, 188), (558, 240), 12)[1:]
        + [(512, 246)]
    )
    right_tuft = catmull_rom_closed(
        [(464, 210), (494, 184), (510, 210), (528, 188), (546, 224), (560, 242), (512, 254)],
        segs=6,
    )
    draw_shiba_ear(fb, right_outer, right_inner, right_tuft, flip=True)

    # Iconic fluffy-cheek Shiba head silhouette
    head_pts = catmull_rom_closed(
        [
            (378, 130),
            (486, 152),
            (558, 216),
            (598, 294),
            (620, 354),
            (576, 412),
            (488, 466),
            (382, 480),
            (276, 466),
            (186, 412),
            (142, 352),
            (164, 288),
            (204, 214),
            (274, 152),
        ],
        segs=12,
    )
    hclip = fb.fill_poly(head_pts, FUR_BASE, outline=INK, outline_w=6.2)

    # Forehead warm highlight & right/bottom shading
    fb.radial_glow(346, 216, 148, 92, FUR_HI, peak_alpha=120, rings=7, clip=hclip)
    fb.radial_glow(542, 368, 128, 138, FUR_MID, peak_alpha=95, rings=6, clip=hclip)

    # Classic Shiba cream urajiro mask
    urajiro_pts = catmull_rom_closed(
        [
            (380, 336),
            (438, 352),
            (494, 334),
            (564, 302),
            (618, 354),
            (582, 420),
            (488, 474),
            (382, 488),
            (276, 474),
            (180, 418),
            (144, 352),
            (198, 298),
            (268, 330),
            (324, 348),
        ],
        segs=10,
    )
    fb.fill_poly(urajiro_pts, CREAM, clip=hclip)
    fb.radial_glow(382, 468, 165, 42, CREAM_SHADE, peak_alpha=125, rings=5, clip=hclip)

    # Cream eyebrow pips
    for ex, ey, ang in [(306, 232, -0.24), (452, 238, 0.24)]:
        fb.fill_ellipse(ex, ey, 26, 14, CREAM, angle=ang, alpha=165, clip=hclip, steps=28)
        fb.fill_ellipse(ex, ey, 19, 10, CREAM, angle=ang, alpha=205, clip=hclip, steps=24)

    # Soft rosy cheek blush on both Shiba cheeks
    fb.radial_glow(240, 379, 44, 26, (242, 128, 116), peak_alpha=115, rings=6, clip=hclip)
    fb.radial_glow(524, 385, 44, 26, (242, 128, 116), peak_alpha=115, rings=6, clip=hclip)

    fb.stroke_closed(head_pts, INK, 5.0)

    # Focused downward eyes locked onto the pouring stream & cup
    eye_specs = [
        (298, 298, 13, 18, (240, 256), (298, 255), (346, 284)),
        (456, 306, 11, 18, (518, 266), (464, 263), (414, 288)),
    ]
    for cx, cy, pdx, pdy, bp0, bp1, bp2 in eye_specs:
        epoly = ellipse_poly(cx, cy, 42, 34, angle=0.05 if cx < 380 else -0.04, steps=36)
        eclip = fb.fill_poly(epoly, (255, 252, 246), outline=INK, outline_w=5.6)
        fb.fill_ellipse(cx, cy - 28, 50, 22, (218, 198, 184), alpha=160, clip=eclip)
        icx, icy = cx + pdx, cy + pdy
        fb.fill_ellipse(icx, icy, 25, 27, (62, 32, 18), clip=eclip)
        fb.fill_ellipse(icx, icy, 20, 21, (124, 66, 30), clip=eclip)
        fb.fill_ellipse(icx, icy, 15, 16, (24, 12, 8), clip=eclip)
        fb.fill_ellipse(icx - 6.5, icy - 9, 5.8, 6.2, WHITE, clip=eclip)
        fb.fill_ellipse(icx + 8.5, icy + 7.5, 3.6, 3.6, (255, 238, 204), clip=eclip)
        fb.fill_poly(
            [(cx - 52, cy - 42), (cx + 52, cy - 42), (cx + 52, cy - 9), (cx - 52, cy - 15)],
            FUR_BASE,
            clip=eclip,
        )
        fb.stroke_closed(epoly, INK, 4.6)
        fb.stroke_open(quad_bezier((cx - 42, cy - 11), (cx, cy - 26), (cx + 42, cy - 8), 18), INK, 6.2)
        fb.stroke_open(quad_bezier(bp0, bp1, bp2, 20), INK, 11.5)

    # Muzzle pads & cute tucked tongue tip
    fb.fill_ellipse(345, 390, 39, 34, CREAM)
    fb.fill_ellipse(417, 392, 39, 34, CREAM)

    tongue_pts = catmull_rom_closed(
        [(395, 414), (421, 415), (434, 439), (419, 458), (398, 451), (391, 432)],
        segs=8,
    )
    tclip = fb.fill_poly(tongue_pts, TONGUE, outline=INK, outline_w=4.8)
    fb.fill_ellipse(424, 433, 12, 13, (252, 168, 174), alpha=175, clip=tclip)
    fb.stroke_open(quad_bezier((404, 418), (414, 433), (416, 448)), TONGUE_D, 3.6, clip=tclip)
    fb.stroke_closed(tongue_pts, INK, 4.0)

    # Determined "w" mouth
    fb.stroke_open(cubic_bezier((322, 412), (344, 438), (374, 428), (380, 404), 20), INK, 5.6)
    fb.stroke_open(cubic_bezier((380, 404), (386, 428), (416, 438), (438, 412), 20), INK, 5.6)
    fb.stroke_open([(380, 388), (380, 406)], INK, 5.2)

    # Glossy dark Shiba nose
    nose_pts = catmull_rom_closed(
        [(380, 352), (412, 354), (422, 372), (402, 396), (380, 402), (358, 396), (338, 372), (348, 354)],
        segs=8,
    )
    fb.fill_poly(nose_pts, INK)
    fb.fill_ellipse(365, 366, 13, 7, (122, 92, 82), alpha=200)
    fb.fill_ellipse(364, 365, 6, 3, (214, 194, 184), alpha=210)
    fb.fill_ellipse(361.5, 380.5, 6.5, 4.5, (16, 8, 6), alpha=230)
    fb.fill_ellipse(398.5, 380.5, 6.5, 4.5, (16, 8, 6), alpha=230)

    # Puffy milk foam speck perched on nose
    fb.fill_ellipse(405, 358, 21, 9.5, (18, 10, 6), alpha=125)
    foam_nose_pts = catmull_rom_closed(
        [(390, 340), (404, 333), (418, 341), (425, 354), (412, 362), (394, 360), (385, 350)],
        segs=6,
    )
    fb.fill_poly(foam_nose_pts, FOAM, outline=INK_SOFT, outline_w=1.8)
    fb.fill_ellipse(400.5, 343.5, 7.5, 5.5, WHITE)

    # Whiskers
    for w_pts in [
        quad_bezier((308, 382), (264, 376), (222, 384), 14),
        quad_bezier((306, 398), (262, 402), (220, 416), 14),
        quad_bezier((454, 386), (498, 382), (538, 390), 14),
        quad_bezier((454, 402), (498, 408), (536, 422), 14),
    ]:
        fb.stroke_open(w_pts, INK_SOFT, 2.4, alpha=170)

    # Comedic sweat drop beside right temple
    sw_pts = (
        cubic_bezier((606, 178), (616, 204), (630, 222), (626, 242), 14)
        + cubic_bezier((626, 242), (622, 260), (590, 260), (586, 242), 14)[1:]
        + cubic_bezier((586, 242), (582, 222), (596, 204), (606, 178), 14)[1:]
    )
    sclip = fb.fill_poly(sw_pts, SWEAT, outline=INK, outline_w=3.8)
    fb.fill_ellipse(612, 250, 20, 12, SWEAT_D, alpha=175, clip=sclip)
    fb.fill_ellipse(599.5, 225, 5.5, 11.0, WHITE, alpha=235, clip=sclip)
    fb.stroke_closed(sw_pts, INK, 3.0)


def draw_counter(fb: Framebuffer) -> None:
    counter_y = 606
    fb.vertical_gradient(
        counter_y,
        FINAL_SIZE,
        [
            (0.0, (108, 62, 32)),
            (0.16, WOOD_MID),
            (0.58, WOOD_LIGHT),
            (0.92, (124, 72, 38)),
            (1.0, WOOD_DARK),
        ],
    )
    fb.fill_rect(0, counter_y, FINAL_SIZE, counter_y + 10, WOOD_EDGE)
    fb.fill_rect(0, counter_y + 10, FINAL_SIZE, counter_y + 15, blend_rgb(WOOD_MID, (198, 134, 78), 0.48))
    # Organic wavy wood grain curves across walnut countertop
    for idx in range(13):
        y_base = counter_y + 30 + idx * 31
        amp = 4.6 + (idx % 3) * 3.0
        gpts = [
            (x, y_base + amp * math.sin((x + idx * 95) / 188.0))
            for x in range(-20, 1060, 28)
        ]
        fb.stroke_ribbon_alpha(
            gpts, WOOD_DARK, 2.2 + (idx % 3) * 0.85,
            alpha=56 if idx % 2 == 0 else 34,
        )
    for px0, px1 in [(180, 104), (830, 916)]:
        fb.stroke_ribbon_alpha([(px0, counter_y + 12), (px1, FINAL_SIZE)], WOOD_EDGE, 2.8, alpha=118)
    # Warm lamp pool reflection on the wooden table around the hero cup
    fb.radial_glow(558, 765, 420, 200, (255, 210, 132), peak_alpha=38, rings=8)


def draw_coffee_bean(fb: Framebuffer, cx: float, cy: float, size: float, angle: float) -> None:
    # Soft grounded shadow under coffee bean
    fb.radial_glow(cx + 5, cy + 7, size * 1.18, size * 0.78, (36, 16, 6), peak_alpha=110, rings=4)
    pts = ellipse_poly(cx, cy, size, size * 0.68, angle=angle, steps=32)
    bclip = fb.fill_poly(pts, (92, 50, 26), outline=INK, outline_w=3.4)
    ca, sa = math.cos(angle), math.sin(angle)
    hi = ellipse_poly(
        cx - sa * size * 0.16 - ca * size * 0.15,
        cy + ca * size * 0.16 - sa * size * 0.15,
        size * 0.62,
        size * 0.24,
        angle=angle - 0.12,
        steps=20,
    )
    fb.fill_poly(hi, (138, 82, 42), alpha=165, clip=bclip)
    def tr(lx: float, ly: float) -> Point:
        return (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)
    crease = cubic_bezier(
        tr(-size * 0.88, -size * 0.08),
        tr(-size * 0.26, -size * 0.34),
        tr(size * 0.26, size * 0.34),
        tr(size * 0.88, size * 0.08),
        16,
    )
    fb.stroke_open(crease, (42, 20, 10), size * 0.15, clip=bclip)
    fb.stroke_open(crease, (166, 108, 60), size * 0.045, alpha=125, clip=bclip)
    fb.stroke_closed(pts, INK, 2.8)


def draw_cup_and_latte_art(fb: Framebuffer) -> None:
    cx = 556.0
    rim_y = 724.0
    rim_rx = 208.0
    rim_ry = 94.0
    saucer_cy = 918.0

    # Soft grounded shadow beneath the saucer on the wood counter
    fb.radial_glow(cx + 12, saucer_cy + 16, 294, 82, (28, 12, 4), peak_alpha=145, rings=8)

    # Cream ceramic saucer with gold trim
    saucer_edge = ellipse_poly(cx, saucer_cy + 10, 264, 62, steps=56)
    fb.fill_poly(saucer_edge, CERAMIC_SHADE, outline=INK, outline_w=4.4)
    saucer_pts = ellipse_poly(cx, saucer_cy, 266, 66, steps=56)
    fb.fill_poly(saucer_pts, CERAMIC, outline=INK, outline_w=4.6)
    fb.fill_ellipse(cx, saucer_cy + 2, 198, 46, (224, 208, 184))
    fb.stroke_ribbon_alpha(ellipse_poly(cx, saucer_cy, 248, 59, steps=56), BRASS, 2.6, alpha=165)
    fb.stroke_closed(saucer_pts, INK, 4.0)

    # Contact shadow of red cup base inside saucer well
    fb.radial_glow(cx + 8, saucer_cy + 4, 168, 44, (54, 20, 10), peak_alpha=130, rings=6)

    # Molded red ceramic cup handle
    handle_outer = cubic_bezier((726, 744), (868, 720), (854, 888), (702, 878), 28)
    handle_inner = cubic_bezier((728, 770), (824, 754), (816, 858), (702, 852), 28)
    handle_ring = handle_outer + list(reversed(handle_inner))
    hclip = fb.fill_poly(handle_ring, CUP_RED)
    fb.stroke_ribbon_alpha(
        cubic_bezier((742, 752), (852, 734), (848, 824), (812, 858), 22),
        CUP_RED_HI, 10.5, alpha=190, clip=hclip, taper=True,
    )
    fb.stroke_ribbon_alpha(
        cubic_bezier((742, 770), (816, 764), (812, 852), (716, 860), 22),
        CUP_RED_D, 8.5, alpha=175, clip=hclip, taper=True,
    )
    fb.stroke_open(handle_outer, INK, 4.6)
    fb.stroke_open(handle_inner, INK, 4.6)

    # Big red ceramic cup body
    cup_body_pts = (
        [(cx - rim_rx + 2, rim_y)]
        + cubic_bezier((cx - rim_rx + 2, rim_y), (cx - rim_rx + 6, rim_y + 116), (cx - 160, 918), (cx - 110, 930), 24)[1:]
        + quad_bezier((cx - 110, 930), (cx, 958), (cx + 110, 930), 24)[1:]
        + cubic_bezier((cx + 110, 930), (cx + 160, 918), (cx + rim_rx - 6, rim_y + 116), (cx + rim_rx - 2, rim_y), 24)[1:]
    )
    cclip = fb.fill_poly(cup_body_pts, CUP_RED, outline=INK, outline_w=5.8)
    hi_pts = (
        cubic_bezier((cx - 178, rim_y + 16), (cx - 174, 830), (cx - 138, 900), (cx - 98, 924), 18)
        + [(cx - 56, 934)]
        + cubic_bezier((cx - 56, 934), (cx - 94, 898), (cx - 116, 824), (cx - 116, rim_y + 16), 18)[1:]
    )
    fb.fill_poly(hi_pts, CUP_RED_HI, alpha=145, clip=cclip)
    # Smooth tapered ceramic glaze reflection (no joint beading!)
    fb.stroke_ribbon_alpha(
        cubic_bezier((cx - 158, rim_y + 52), (cx - 154, 818), (cx - 130, 868), (cx - 108, 892), 20),
        (255, 226, 216), 8.2, alpha=165, clip=cclip, taper=True,
    )
    fb.radial_glow(cx + 152, rim_y + 130, 130, 145, CUP_RED_D, peak_alpha=155, rings=6, clip=cclip)
    fb.radial_glow(cx, 944, 175, 36, (76, 12, 12), peak_alpha=125, rings=4, clip=cclip)
    fb.stroke_closed(cup_body_pts, INK, 4.8)

    # Thick cream ceramic rim
    outer_rim = ellipse_poly(cx, rim_y, rim_rx, rim_ry, steps=60)
    fb.fill_poly(outer_rim, CERAMIC, outline=INK, outline_w=5.2)
    fb.stroke_ribbon_alpha(outer_rim[32:54], (255, 254, 248), 5.0, alpha=210, taper=True)
    fb.stroke_closed(outer_rim, INK, 4.4)

    # Espresso crema surface
    coffee_rx = rim_rx - 20
    coffee_ry = rim_ry - 16
    coffee_pts = ellipse_poly(cx, rim_y + 2, coffee_rx, coffee_ry, steps=60)
    cof_clip = fb.fill_poly(coffee_pts, COFFEE_MID)
    crema_ring_pts = ellipse_poly(cx, rim_y + 2, coffee_rx - 10, coffee_ry - 8, steps=60)
    fb.stroke_ribbon_alpha(
        crema_ring_pts + [crema_ring_pts[0], crema_ring_pts[1]],
        COFFEE_CREMA, 18.0, alpha=130, clip=cof_clip,
    )
    fb.radial_glow(cx, rim_y - 68, coffee_rx + 12, 72, COFFEE_DARK, peak_alpha=120, rings=5, clip=cof_clip)

    # Hero latte art: cream paw print with crisp espresso heart in the pad
    art_cx = cx
    art_cy = rim_y + 16.0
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
        segs=8,
    )
    pad_outer = catmull_rom_closed(
        [(art_cx + (x - art_cx) * 1.045, art_cy + 12 + (y - (art_cy + 12)) * 1.06) for x, y in [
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
        ]],
        segs=8,
    )
    fb.fill_poly(pad_outer, FOAM_WARM, alpha=160, clip=cof_clip)
    toes = [
        (art_cx - 98, art_cy - 14, 24, 15, -0.44),
        (art_cx - 46, art_cy - 44, 26, 16, -0.22),
        (art_cx + 46, art_cy - 44, 26, 16, 0.22),
        (art_cx + 98, art_cy - 14, 24, 15, 0.44),
    ]
    for tx, ty, rx, ry, ang in toes:
        fb.fill_ellipse(tx, ty, rx + 3, ry + 2.5, FOAM_WARM, angle=ang, alpha=155, clip=cof_clip, steps=28)

    fb.fill_poly(pad_pts, (255, 251, 240), clip=cof_clip)
    fb.fill_ellipse(art_cx - 34, art_cy + 10, 22, 13, WHITE, angle=-0.2, alpha=175, clip=cof_clip, steps=24)
    fb.fill_ellipse(art_cx + 34, art_cy + 10, 22, 13, WHITE, angle=0.2, alpha=175, clip=cof_clip, steps=24)
    for tx, ty, rx, ry, ang in toes:
        fb.fill_ellipse(tx, ty, rx, ry, (255, 251, 240), angle=ang, clip=cof_clip, steps=28)
        fb.fill_ellipse(tx - 2, ty - 2, rx * 0.64, ry * 0.58, WHITE, angle=ang, alpha=210, clip=cof_clip, steps=20)

    # High-contrast espresso heart inside main paw pad
    fb.fill_poly(heart_poly(art_cx, art_cy + 14, 28.5, 21.0), (86, 44, 20), clip=cof_clip)
    fb.fill_poly(heart_poly(art_cx, art_cy + 15, 20.0, 14.8), COFFEE_DARK, alpha=235, clip=cof_clip)

    # Micro-ripples at milk stream landing point (smooth ribbon strokes)
    for rr_x, rr_y, al in [(16, 7, 190), (27, 11, 120), (38, 16, 65)]:
        rp = ellipse_poly(556.0, 706.0, rr_x, rr_y, steps=36)
        fb.stroke_ribbon_alpha(rp + [rp[0], rp[1]], (255, 246, 226), 2.1, alpha=al, clip=cof_clip)
    fb.stroke_closed(coffee_pts, INK_SOFT, 2.8, alpha=195)


def draw_left_paw(fb: Framebuffer) -> None:
    sleeve_pts = catmull_rom_closed([(182, 526), (242, 534), (238, 594), (164, 590)], segs=8)
    lsc = fb.fill_poly(sleeve_pts, SHIRT, outline=INK, outline_w=5.0)
    fb.fill_poly([(146, 576), (250, 576), (250, 608), (146, 608)], SHIRT_SHADE, alpha=180, clip=lsc)
    fb.stroke_closed(sleeve_pts, INK, 4.2)

    # Soft grounded shadow of forearm resting on wooden counter
    fb.radial_glow(228, 742, 72, 134, (36, 16, 6), peak_alpha=98, rings=6)

    arm_pts = catmull_rom_closed(
        [(164, 586), (232, 586), (266, 704), (318, 814), (266, 860), (204, 782), (152, 670)],
        segs=10,
    )
    aclip = fb.fill_poly(arm_pts, FUR_BASE, outline=INK, outline_w=5.4)
    fb.radial_glow(172, 706, 52, 128, FUR_HI, peak_alpha=110, rings=5, clip=aclip)
    fb.radial_glow(286, 748, 66, 126, FUR_MID, peak_alpha=120, rings=5, clip=aclip)
    fb.radial_glow(286, 834, 48, 46, CREAM, peak_alpha=115, rings=4, clip=aclip)
    fb.stroke_closed(arm_pts, INK, 4.6)

    # Soft grounded shadow under left paw near saucer rim
    fb.radial_glow(312, 874, 72, 36, (38, 16, 6), peak_alpha=118, rings=5)

    paw_pts = catmull_rom_closed(
        [(248, 822), (294, 800), (356, 820), (374, 858), (342, 894), (276, 892), (238, 862)],
        segs=10,
    )
    pclip = fb.fill_poly(paw_pts, FUR_BASE, outline=INK, outline_w=5.2)
    fb.fill_ellipse(324, 860, 56, 38, CREAM, angle=0.12, alpha=235, clip=pclip, steps=28)
    for crease in [
        quad_bezier((316, 818), (332, 838), (332, 864), 12),
        quad_bezier((342, 828), (354, 846), (352, 868), 12),
        quad_bezier((292, 828), (308, 850), (306, 876), 12),
    ]:
        fb.stroke_open(crease, INK_SOFT, 3.6, alpha=235, clip=pclip)
    fb.stroke_closed(paw_pts, INK, 4.4)


def draw_right_arm_and_pitcher(fb: Framebuffer) -> Point:
    pcx, pcy = 736.0, 480.0
    ang = -0.46

    def tp(lx: float, ly: float) -> Point:
        return rot_pt(pcx + lx, pcy + ly, pcx, pcy, ang)

    gp_cx, gp_cy = tp(134, 14)

    # Right arm behind pitcher
    r_sleeve = catmull_rom_closed([(486, 496), (534, 512), (532, 574), (484, 566)], segs=8)
    arm_pts = catmull_rom_closed(
        [(516, 518), (646, 536), (788, 522), (848, 466), (886, 486), (850, 564), (736, 594), (512, 572)],
        segs=10,
    )
    aclip = fb.fill_poly(arm_pts, FUR_BASE, outline=INK, outline_w=5.4)
    fb.fill_poly(
        [(508, 502), (766, 506), (856, 456), (846, 508), (710, 554), (508, 540)],
        FUR_HI, alpha=110, clip=aclip,
    )
    fb.fill_poly(
        [(508, 546), (766, 546), (898, 486), (892, 610), (508, 610)],
        FUR_MID, alpha=125, clip=aclip,
    )
    fb.fill_poly(
        [(522, 554), (748, 564), (848, 524), (844, 568), (734, 602), (518, 582)],
        CREAM, alpha=190, clip=aclip,
    )
    fb.stroke_closed(arm_pts, INK, 4.6)

    rsc = fb.fill_poly(r_sleeve, SHIRT, outline=INK, outline_w=5.0)
    fb.fill_poly([(506, 496), (546, 496), (546, 588), (506, 588)], SHIRT_SHADE, alpha=155, clip=rsc)
    fb.stroke_open([(506, 504), (506, 566)], INK_SOFT, 2.4, alpha=110, clip=rsc)
    fb.stroke_closed(r_sleeve, INK, 4.2)

    # Pitcher handle
    h_outer = cubic_bezier(tp(82, -46), tp(198, -68), tp(186, 108), tp(76, 86), 28)
    h_inner = cubic_bezier(tp(82, -24), tp(162, -42), tp(154, 82), tp(76, 64), 28)
    h_ring = h_outer + list(reversed(h_inner))
    phclip = fb.fill_poly(h_ring, STEEL_MID)
    fb.stroke_open(cubic_bezier(tp(92, -38), tp(186, -54), tp(178, 86), tp(88, 76), 22), STEEL_LIGHT, 8.0, alpha=215, clip=phclip)
    fb.stroke_open(cubic_bezier(tp(86, -24), tp(160, -34), tp(152, 76), tp(86, 64), 22), STEEL_DEEP, 6.0, alpha=180, clip=phclip)
    fb.stroke_open(h_outer, INK, 4.2)
    fb.stroke_open(h_inner, INK, 4.2)

    # Main pitcher body + flared pouring spout
    body_pts = (
        cubic_bezier(tp(-84, -76), tp(-116, -78), tp(-142, -88), tp(-154, -84), 14)
        + cubic_bezier(tp(-154, -84), tp(-142, -62), tp(-108, -32), tp(-94, -4), 14)[1:]
        + cubic_bezier(tp(-94, -4), tp(-92, 34), tp(-88, 68), tp(-82, 100), 14)[1:]
        + quad_bezier(tp(-82, 100), tp(0, 128), tp(86, 98), 20)[1:]
        + cubic_bezier(tp(86, 98), tp(96, 38), tp(90, -28), tp(86, -74), 16)[1:]
    )
    bclip = fb.fill_poly(body_pts, STEEL_MID, outline=INK, outline_w=5.2)
    for bx0, bx1, col, al in [
        (-128, -54, STEEL_DARK, 195),
        (-54, -22, STEEL_LIGHT, 238),
        (-22, 6, WHITE, 224),
        (6, 38, STEEL_MID, 200),
        (38, 72, STEEL_DARK, 210),
        (72, 106, STEEL_DEEP, 200),
    ]:
        fb.fill_poly([tp(bx0, -108), tp(bx1, -108), tp(bx1, 134), tp(bx0, 134)], col, alpha=al, clip=bclip)
    fb.fill_poly([tp(-82, 34), tp(28, 34), tp(36, 120), tp(-80, 120)], STEEL_WARM, alpha=88, clip=bclip)
    fb.stroke_open([tp(-150, -82), tp(-84, -52)], STEEL_DEEP, 3.6, alpha=190, clip=bclip)
    fb.stroke_closed(body_pts, INK, 4.4)

    # Top elliptical rim + creamy white steamed milk visible inside
    rc = tp(0, -76)
    ri = tp(0, -74)
    rim_outer = ellipse_poly(rc[0], rc[1], 88, 28, angle=ang, steps=48)
    rim_inner = ellipse_poly(ri[0], ri[1], 74, 21, angle=ang, steps=48)
    fb.fill_poly(rim_outer, STEEL_DARK, outline=INK, outline_w=4.8)
    mclip = fb.fill_poly(rim_inner, STEEL_DEEP)
    mc = tp(-14, -67)
    mc2 = tp(-18, -69)
    fb.fill_ellipse(mc[0], mc[1], 68, 20, FOAM_WARM, angle=ang, clip=mclip, steps=40)
    fb.fill_ellipse(mc2[0], mc2[1], 56, 15, (255, 252, 245), angle=ang, clip=mclip, steps=36)
    fb.stroke_open(quad_bezier(tp(-52, -70), tp(-14, -80), tp(24, -72), 16), WHITE, 4.5, alpha=235, clip=mclip)
    fb.stroke_closed(rim_outer, INK, 4.0)

    # Right Shiba paw gripping firmly OVER the steel handle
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
        segs=10,
    )
    gclip = fb.fill_poly(paw_wrap_pts, FUR_BASE, outline=INK, outline_w=5.0)
    fb.fill_ellipse(gp_cx - 20, gp_cy + 4, 24, 34, CREAM, angle=ang + 0.1, alpha=225, clip=gclip, steps=24)
    fb.fill_ellipse(gp_cx + 4, gp_cy + 38, 42, 24, FUR_MID, alpha=110, clip=gclip)
    for dy in (-15, 5, 25):
        p0 = rot_pt(gp_cx - 34, gp_cy + dy, gp_cx, gp_cy, ang + 0.14)
        p1 = rot_pt(gp_cx - 8, gp_cy + dy - 4, gp_cx, gp_cy, ang + 0.14)
        p2 = rot_pt(gp_cx + 20, gp_cy + dy, gp_cx, gp_cy, ang + 0.14)
        fb.stroke_open(quad_bezier(p0, p1, p2, 12), INK_SOFT, 3.8, alpha=235, clip=gclip)
    fb.stroke_closed(paw_wrap_pts, INK, 4.2)

    return tp(-150, -82)


def draw_milk_stream(fb: Framebuffer, spout_tip: Point) -> None:
    sx, sy = spout_tip
    ex, ey = 556.0, 706.0
    center_pts = cubic_bezier((sx, sy + 2), (sx - 12, sy + 64), (ex + 4, ey - 84), (ex, ey), 32)
    left_edge: List[Point] = []
    right_edge: List[Point] = []
    n = len(center_pts)
    for i, (px, py) in enumerate(center_pts):
        t = i / max(1, n - 1)
        half_w = 8.6 * (1.0 - t) + 5.8 * t - 2.1 * math.sin(t * math.pi)
        left_edge.append((px - half_w, py))
        right_edge.append((px + half_w, py))
    ribbon = left_edge + list(reversed(right_edge))
    fb.fill_poly(ribbon, (255, 251, 240), outline=INK_SOFT, outline_w=1.8)
    fb.stroke_open(center_pts, WHITE, 5.6)
    fb.fill_ellipse(ex, ey + 0.5, 14.0, 7.0, (255, 251, 240))
    fb.fill_ellipse(ex - 1.5, ey - 1.2, 7.0, 3.2, WHITE)
    for dx, dy, dr in [(-16, -9, 3.4), (15, -11, 3.0), (21, -3, 2.3), (-9, -18, 2.1)]:
        fb.fill_ellipse(ex + dx, ey + dy, dr, dr, FOAM, alpha=240)


def draw_steam_and_atmosphere(fb: Framebuffer) -> None:
    # Three delicate translucent steam curls rising gently off the sides
    wisps = [
        cubic_bezier((412, 668), (382, 616), (446, 566), (416, 514), 24),
        cubic_bezier((676, 656), (712, 600), (656, 542), (696, 488), 24),
        cubic_bezier((716, 676), (748, 636), (722, 594), (744, 562), 20),
    ]
    for idx, wpts in enumerate(wisps):
        fb.stroke_ribbon_alpha(wpts, (255, 248, 232), 18.0 if idx < 2 else 13.0, alpha=22, taper=True)
        fb.stroke_ribbon_alpha(wpts, (255, 250, 238), 9.5 if idx < 2 else 6.8, alpha=38, taper=True)

    # Warm floating cafe dust motes in pendant light pools
    for mx, my, mr, ma in [
        (106, 208, 4.0, 145),
        (168, 254, 3.0, 120),
        (864, 198, 4.2, 155),
        (912, 268, 2.8, 125),
        (792, 162, 3.2, 135),
        (146, 164, 2.8, 130),
        (652, 238, 3.0, 110),
    ]:
        fb.radial_glow(mx, my, mr * 2.2, mr * 2.2, (255, 236, 178), peak_alpha=ma, rings=3)


def render_rgb() -> bytes:
    fb = Framebuffer(CW, WALL_MID)
    draw_cafe_background(fb)
    draw_pendant_lamp(fb, 122, 26, w=118, h=76)
    draw_pendant_lamp(fb, 898, 20, w=126, h=80)
    draw_shiba_body(fb)
    draw_shiba_head(fb)
    draw_counter(fb)
    for bx, by, bsz, bang in [
        (106, 868, 31, 0.42),
        (182, 932, 27, -0.55),
        (166, 818, 22, 1.12),
        (892, 916, 30, -0.38),
        (946, 852, 24, 0.78),
    ]:
        draw_coffee_bean(fb, bx, by, bsz, bang)
    draw_cup_and_latte_art(fb)
    draw_left_paw(fb)
    spout_tip = draw_right_arm_and_pitcher(fb)
    draw_milk_stream(fb, spout_tip)
    draw_steam_and_atmosphere(fb)
    return fb.downsample_2x()


def main() -> None:
    rgb = render_rgb()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "entry.png")
    write_png(out_path, FINAL_SIZE, FINAL_SIZE, rgb)
    try:
        os.chmod(out_path, 0o644)
    except OSError:
        pass


if __name__ == "__main__":
    main()
