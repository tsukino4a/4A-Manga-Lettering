"""Parametric, smooth manga vector symbols (G-pen ribbon envelopes + low-frequency organic shape controls).

Design principles:
  - Zero high-frequency sinusoidal jitter or beaded dot-line artifacts.
  - Open strokes are rendered as true variable-width smooth ribbon polygons (crisp tapered tips,
    full mid-strokes, clean rounded caps).
  - Shape variation is driven by explicit, smooth geometric controls:
      Global: `aspect`, `lean`, `bend`, `asym`, `taper`, `sketch` (mild random low-freq organic feel)
      Per-symbol: `roundness`, `cleft`, `point`, `belly`, `gap`, `curve`, `count`, `spread`,
                  `curl`, `waves`, `amp`, `sharp`, `jag`, `highlight`, etc.
"""
from math import atan2, cos, hypot, pi, sin
from PIL import Image, ImageColor, ImageDraw, ImageFilter

import warp as warp_mod


def _rgba(color, alpha=1.0):
    rgb = ImageColor.getrgb(color)
    return (*rgb, max(0, min(255, round(255 * float(alpha)))))


def _soft_ellipse(size, box, color, alpha_f, blur_r):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=max(0, min(255, round(255 * alpha_f))))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(1.0, blur_r)))
    img = Image.new("RGBA", size, (*ImageColor.getrgb(color), 0))
    img.putalpha(mask)
    return img


def _cubic_bezier(p0, p1, p2, p3, steps=28):
    pts = []
    for k in range(steps + 1):
        t = k / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.append((x, y))
    return pts


def _ribbon_polygon(pts, half_widths, cap_start=True, cap_end=True):
    """Build a single smooth variable-width stroke polygon along `pts` with optional round caps."""
    n = len(pts)
    if n < 2:
        return []
    left, right, tangents = [], [], []
    for i in range(n):
        p_prev = pts[max(0, i - 1)]
        p_next = pts[min(n - 1, i + 1)]
        tx, ty = p_next[0] - p_prev[0], p_next[1] - p_prev[1]
        tl = max(1e-6, hypot(tx, ty))
        tx, ty = tx / tl, ty / tl
        tangents.append((tx, ty))
        nx, ny = -ty, tx
        r = max(0.0, half_widths[i])
        left.append((pts[i][0] + nx * r, pts[i][1] + ny * r))
        right.append((pts[i][0] - nx * r, pts[i][1] - ny * r))
    poly = list(left)
    r_end = half_widths[-1]
    if cap_end and r_end >= 1.2:
        tx, ty = tangents[-1]
        a0 = atan2(tx, -ty)
        for k in range(1, 8):
            a = a0 - pi * k / 8
            poly.append((pts[-1][0] + cos(a) * r_end, pts[-1][1] + sin(a) * r_end))
    poly.extend(reversed(right))
    r_start = half_widths[0]
    if cap_start and r_start >= 1.2:
        tx, ty = tangents[0]
        a0 = atan2(-tx, ty)
        for k in range(1, 8):
            a = a0 - pi * k / 8
            poly.append((pts[0][0] + cos(a) * r_start, pts[0][1] + sin(a) * r_start))
    return poly


def _taper_profile(n, base_hw, taper_start=0.75, taper_end=0.75, power=0.65, peak_pos=0.5):
    ws = []
    for i in range(n):
        t = i / max(1, n - 1)
        if t <= peak_pos:
            u = t / max(1e-4, peak_pos)
            f = (1.0 - taper_start) + taper_start * (sin(u * pi * 0.5) ** power)
        else:
            u = (1.0 - t) / max(1e-4, 1.0 - peak_pos)
            f = (1.0 - taper_end) + taper_end * (sin(u * pi * 0.5) ** power)
        ws.append(max(0.4, base_hw * f))
    return ws


def _draw_ribbon(draw, pts, half_widths, fill, outline, ow, cap_start=True, cap_end=True):
    if len(pts) < 2:
        return
    if outline and ow > 0:
        out_hw = [r + ow for r in half_widths]
        poly_out = _ribbon_polygon(pts, out_hw, cap_start=True, cap_end=True)
        if len(poly_out) >= 3:
            draw.polygon(poly_out, fill=outline)
    poly = _ribbon_polygon(pts, half_widths, cap_start=cap_start, cap_end=cap_end)
    if len(poly) >= 3:
        draw.polygon(poly, fill=fill)


def _draw_closed_shape(draw, pts, fill, outline, ow):
    if len(pts) < 3:
        return
    if outline and ow > 0:
        closed = list(pts) + [pts[0]] if pts[0] != pts[-1] else list(pts)
        w2 = max(2, round(ow * 2))
        r = ow
        draw.line(closed, fill=outline, width=w2, joint="curve")
        for px, py in closed:
            draw.ellipse([px - r, py - r, px + r, py + r], fill=outline)
    if fill is not None:
        draw.polygon(pts, fill=fill)


def _resolve_warp_cfg(item, rng):
    """Extract unified high-impact warp/pull parameters (drops weak jittery defaults)."""
    sk = max(0.0, min(1.0, float(item.get("sketch", 0.0))))
    w_cfg = warp_mod._extract_warp(item, rng=rng, default_sketch=sk)
    return sk, w_cfg


def draw_symbol(layer, style, w, h, ink, paper, rng, item=None):
    """Render one of the 16 parametric pure-vector manga symbols onto `layer`."""
    item = item or {}
    d = ImageDraw.Draw(layer)
    cx, cy = layer.width / 2.0, layer.height / 2.0
    s = min(w, h)
    outline = item.get("outline", paper)
    ow = max(1, round(s * float(item.get("line", 0.052))))
    sk, w_cfg = _resolve_warp_cfg(item, rng)

    def xform(pts):
        if not w_cfg:
            return pts
        return warp_mod.deform_pts(pts, cx, cy, w, h, **w_cfg)

    if style == "heart":
        # Parametric Bezier heart + optional `v_style` (manga thick V-heart) or `hollow` (open-center ♡)
        if item.get("v_style"):
            # Classic manga hand-drawn thick V-heart (Fig 1 / Fig 5 / Fig 6): two plump rounded strokes joined cleanly at base
            base_hw = max(2.2, s * float(item.get("stroke", 0.115)))
            spread = max(0.35, min(1.4, float(item.get("spread", 1.0))))
            p_l = (cx - s * 0.28 * spread, cy - s * 0.24)
            p_b = (cx, cy + s * 0.24)
            p_r = (cx + s * 0.28 * spread, cy - s * 0.24)
            arm_l = xform(_cubic_bezier(p_l, (cx - s * 0.20 * spread, cy + s * 0.01), (cx - s * 0.08, cy + s * 0.16), p_b, 18))
            arm_r = xform(_cubic_bezier(p_r, (cx + s * 0.20 * spread, cy + s * 0.01), (cx + s * 0.08, cy + s * 0.16), p_b, 18))
            hw_l = _taper_profile(len(arm_l), base_hw, taper_start=0.12, taper_end=0.22, peak_pos=0.4)
            hw_r = _taper_profile(len(arm_r), base_hw, taper_start=0.12, taper_end=0.22, peak_pos=0.4)
            if outline and ow > 0:
                _draw_ribbon(d, arm_l, [r + ow for r in hw_l], outline, None, 0, cap_start=True, cap_end=True)
                _draw_ribbon(d, arm_r, [r + ow for r in hw_r], outline, None, 0, cap_start=True, cap_end=True)
            _draw_ribbon(d, arm_l, hw_l, ink, None, 0, cap_start=True, cap_end=True)
            _draw_ribbon(d, arm_r, hw_r, ink, None, 0, cap_start=True, cap_end=True)
            return

        roundness = max(0.0, min(1.0, float(item.get("roundness", 0.52))))
        cleft = max(0.0, min(1.0, float(item.get("cleft", 0.48))))
        point = max(0.0, min(1.0, float(item.get("point", 0.50))))
        hl_scale = max(0.0, min(1.5, float(item.get("highlight", 1.0))))
        hollow = bool(item.get("hollow", False))

        rx = s * (0.36 + 0.14 * roundness)
        top_dip_y = cy - s * (0.28 - 0.20 * cleft)
        top_peak_y = cy - s * (0.34 + 0.11 * roundness)
        bot_y = cy + s * (0.32 + 0.17 * point)
        lobe_ctrl_x = rx * (0.48 + 0.26 * roundness)
        side_y_hi = cy - s * (0.14 + 0.08 * roundness)
        side_y_lo = cy + s * (0.06 + 0.09 * (1.0 - point))
        tip_ctrl_x = rx * (0.38 - 0.24 * point)
        tip_ctrl_y = bot_y - s * (0.10 + 0.08 * point)

        top = (cx, top_dip_y)
        right_mid = (cx + rx, (side_y_hi + side_y_lo) * 0.5)
        bot = (cx, bot_y)
        left_mid = (cx - rx, (side_y_hi + side_y_lo) * 0.5)

        seg1 = _cubic_bezier(top, (cx + lobe_ctrl_x * 0.55, top_peak_y), (cx + rx, top_peak_y), right_mid, 28)
        seg2 = _cubic_bezier(right_mid, (cx + rx, side_y_lo + s * 0.09), (cx + tip_ctrl_x, tip_ctrl_y), bot, 28)
        seg3 = _cubic_bezier(bot, (cx - tip_ctrl_x, tip_ctrl_y), (cx - rx, side_y_lo + s * 0.09), left_mid, 28)
        seg4 = _cubic_bezier(left_mid, (cx - rx, top_peak_y), (cx - lobe_ctrl_x * 0.55, top_peak_y), top, 28)
        pts = xform(seg1[:-1] + seg2[:-1] + seg3[:-1] + seg4)

        if hollow:
            sw = max(2, round(s * float(item.get("stroke", 0.09))))
            if outline and ow > 0:
                _draw_closed_shape(d, pts, None, outline, sw * 0.5 + ow)
            _draw_closed_shape(d, pts, None, ink, sw * 0.5)
            # Fill interior with paper if requested, else transparent hollow
            if item.get("fill"):
                d.polygon(pts, fill=item["fill"])
            return

        _draw_closed_shape(d, pts, ink, outline, ow)

        if hl_scale > 0.05:
            hl_cx = cx - rx * 0.44
            hl_cy = top_peak_y + s * 0.21
            hrx = s * 0.078 * hl_scale * (0.85 + 0.3 * roundness)
            hry = s * 0.052 * hl_scale
            hl = [(hl_cx + hrx * cos(a) - hry * 0.35 * sin(a), hl_cy + hry * sin(a) + hrx * 0.25 * cos(a))
                  for a in (2 * pi * i / 28 for i in range(29))]
            d.polygon(xform(hl), fill=_rgba("#ffffff", 0.78))

    elif style == "sweat":
        # Parametric Bezier teardrop:
        #   point     (0..1): top tip elongation & sharpness
        #   belly     (0..1): lower bulb width & fullness
        #   bend   (-0.5..0.5): natural cheek-hugging curve
        #   highlight (0..1): specular highlight size
        point = max(0.0, min(1.0, float(item.get("point", 0.50))))
        belly = max(0.0, min(1.0, float(item.get("belly", 0.52))))
        hl_scale = max(0.0, min(1.5, float(item.get("highlight", 1.0))))

        top_y = cy - h * (0.37 + 0.11 * point)
        bot_y = cy + h * (0.37 + 0.06 * belly)
        max_rx = w * (0.24 + 0.15 * belly)
        # Keep lower bulb a true smooth circular/elliptical arc (kappa = 0.552) so bottom never looks flat
        bulb_ry = min((bot_y - top_y) * 0.42, max_rx * (0.94 + 0.12 * (1.0 - belly)))
        belly_y = bot_y - bulb_ry
        kappa = 0.55228
        neck_x = max_rx * (0.30 - 0.18 * point)
        neck_y = top_y + (belly_y - top_y) * (0.38 + 0.12 * point)

        top = (cx, top_y)
        r_mid = (cx + max_rx, belly_y)
        bot = (cx, bot_y)
        l_mid = (cx - max_rx, belly_y)

        s1 = _cubic_bezier(top, (cx + neck_x, neck_y), (cx + max_rx, belly_y - bulb_ry * 0.62), r_mid, 28)
        s2 = _cubic_bezier(r_mid, (cx + max_rx, belly_y + bulb_ry * kappa), (cx + max_rx * kappa, bot_y), bot, 24)
        s3 = _cubic_bezier(bot, (cx - max_rx * kappa, bot_y), (cx - max_rx, belly_y + bulb_ry * kappa), l_mid, 24)
        s4 = _cubic_bezier(l_mid, (cx - max_rx, belly_y - bulb_ry * 0.62), (cx - neck_x, neck_y), top, 28)
        pts = xform(s1[:-1] + s2[:-1] + s3[:-1] + s4)
        _draw_closed_shape(d, pts, ink, outline, ow)

        if hl_scale > 0.05:
            hl_cx = cx - max_rx * 0.36
            hl_cy = belly_y + bulb_ry * 0.24
            hrx = max_rx * 0.15 * hl_scale
            hry = bulb_ry * 0.24 * hl_scale
            hl = [(hl_cx + hrx * cos(a), hl_cy + hry * sin(a)) for a in (2 * pi * i / 28 for i in range(29))]
            d.polygon(xform(hl), fill=_rgba("#ffffff", 0.84))

    elif style == "anger":
        # Clean manga cross-vein mark: 4 crisp smooth tapered G-pen arcs curving outward
        #   gap   (0..1): inner center gap
        #   curve (0..1): arc bend tightness
        #   taper (0..1): tip sharpness
        gap = max(0.0, min(1.0, float(item.get("gap", 0.48))))
        curve = max(0.0, min(1.0, float(item.get("curve", 0.52))))
        taper = max(0.0, min(1.0, float(item.get("taper", 0.78))))
        base_hw = max(1.8, s * float(item.get("stroke", 0.056)))

        g = s * (0.065 + 0.055 * gap)
        arm = s * (0.37 - 0.03 * gap)
        corner_pull = s * (0.04 + 0.10 * (1.0 - curve))
        quads = ((-1, -1), (1, -1), (1, 1), (-1, 1))
        for sx_q, sy_q in quads:
            # Smooth L-bend arc from horizontal arm -> corner -> vertical arm
            p0 = (cx + sx_q * arm, cy + sy_q * g)
            p1 = (cx + sx_q * (g + corner_pull), cy + sy_q * (g + corner_pull * 0.15))
            p2 = (cx + sx_q * (g + corner_pull * 0.15), cy + sy_q * (g + corner_pull))
            p3 = (cx + sx_q * g, cy + sy_q * arm)
            arc = xform(_cubic_bezier(p0, p1, p2, p3, 28))
            hw = _taper_profile(len(arc), base_hw, taper_start=taper, taper_end=taper, power=0.62)
            _draw_ribbon(d, arc, hw, ink, outline, ow, cap_start=taper < 0.7, cap_end=taper < 0.7)

    elif style == "breath":
        # Soft directional exhale cloud puff, OR manga fine-inked soft cloud puff when `inked: true` (Fig 2)
        spread = max(0.3, min(1.6, float(item.get("spread", 1.0))))
        alpha = float(item.get("paper_alpha", 0.78))
        col = item.get("color", paper)
        if item.get("inked"):
            # Manga thin-inked multi-lobe soft puff (Fig 2 bottom puffs)
            lobes = max(2, min(5, int(item.get("lobes", 3))))
            amp = float(item.get("amp", 0.18))
            pts = []
            for k in range(181):
                a = 2 * pi * k / 180
                r = 0.88 - amp * (abs(sin(0.5 * lobes * a + 0.4)) ** 2.2)
                pts.append((cx + w * 0.45 * spread * r * cos(a), cy + h * 0.42 * spread * r * sin(a)))
            pts = xform(pts)
            line_w = max(1, round(s * float(item.get("line", 0.022))))
            d.polygon(pts, fill=_rgba(col, alpha))
            d.line(pts, fill=ink, width=line_w, joint="curve")
            return
        puffs = [
            (-0.30, 0.12, 0.13, 0.11, 0.72),
            (-0.14, 0.04, 0.21, 0.18, 0.90),
            (0.06, -0.04, 0.27, 0.23, 0.96),
            (0.24, -0.10, 0.23, 0.20, 0.80),
            (0.14, 0.09, 0.20, 0.17, 0.75),
        ]
        for u, v, rx_r, ry_r, a_mul in puffs:
            px, py = xform([(cx + w * u, cy + h * v)])[0]
            rx = w * rx_r * spread
            ry = h * ry_r * spread
            layer.alpha_composite(_soft_ellipse(
                layer.size, [px - rx, py - ry, px + rx, py + ry],
                col, alpha * a_mul, max(2.0, s * 0.085),
            ))

    elif style == "vibe":
        # Smooth manga vibration wave ribbons (clean tapered tips, zero jaggedness)
        count = max(1, min(5, int(item.get("count", 3))))
        waves = max(0.5, min(4.0, float(item.get("waves", 1.75))))
        amp = max(0.02, min(0.18, float(item.get("amp", 0.068))))
        taper = max(0.0, min(1.0, float(item.get("taper", 0.82))))
        base_hw = max(1.6, s * float(item.get("stroke", 0.040)))

        for idx in range(count):
            pos = 0.0 if count == 1 else (idx / (count - 1) - 0.5)
            span_h = h * (0.86 if abs(pos) < 0.1 else (0.70 if abs(pos) < 0.4 else 0.58))
            pts = []
            steps = 36
            for k in range(steps + 1):
                t = k / steps
                # Smooth envelope fades wave amplitude slightly near ends for organic look
                env = 0.65 + 0.35 * sin(t * pi)
                px = cx + pos * w * 0.56 + sin(t * pi * 2 * waves) * w * amp * env
                py = cy + (t - 0.5) * span_h
                pts.append((px, py))
            pts = xform(pts)
            hw = _taper_profile(len(pts), base_hw, taper_start=taper, taper_end=taper, power=0.65)
            _draw_ribbon(d, pts, hw, ink, outline, ow, cap_start=taper < 0.7, cap_end=taper < 0.7)

    elif style == "note":
        # Clean tilted eighth note with smooth flowing flag seamlessly joined to stem
        taper = max(0.0, min(1.0, float(item.get("taper", 0.55))))
        stem_hw = max(1.8, s * 0.044)
        # Tilted oval notehead
        hcx, hcy = cx - s * 0.14, cy + s * 0.25
        hrx, hry = s * 0.175, s * 0.125
        tilt = -0.36
        ct, st_a = cos(tilt), sin(tilt)
        head = []
        for i in range(41):
            a = 2 * pi * i / 40
            lx, ly = hrx * cos(a), hry * sin(a)
            head.append((hcx + lx * ct - ly * st_a, hcy + lx * st_a + ly * ct))
        # Stem smoothly connects right edge of head upward
        sx0 = hcx + hrx * 0.82 * ct
        sy0 = hcy + hrx * 0.82 * st_a
        stem = _cubic_bezier((sx0, sy0), (sx0, cy + s * 0.02), (sx0 + s * 0.01, cy - s * 0.18), (sx0, cy - s * 0.36), 24)
        # Graceful sweeping flag from top of stem
        flag = _cubic_bezier(
            (sx0, cy - s * 0.36),
            (sx0 + s * 0.18, cy - s * 0.30),
            (sx0 + s * 0.32, cy - s * 0.12),
            (sx0 + s * 0.16, cy + s * 0.05),
            28,
        )
        stem_x = xform(stem)
        flag_x = xform(flag)
        head_x = xform(head)
        stem_w = _taper_profile(len(stem_x), stem_hw, taper_start=0.15, taper_end=0.15)
        flag_w = _taper_profile(len(flag_x), stem_hw * 1.45, taper_start=0.25, taper_end=0.90, peak_pos=0.35)
        if outline and ow > 0:
            # Unified outline pass first so stem, flag and head merge into one crisp silhouette
            _draw_ribbon(d, stem_x, [r + ow for r in stem_w], outline, None, 0)
            _draw_ribbon(d, flag_x, [r + ow for r in flag_w], outline, None, 0)
            _draw_closed_shape(d, head_x, outline, outline, ow)
        _draw_ribbon(d, stem_x, stem_w, ink, None, 0)
        _draw_ribbon(d, flag_x, flag_w, ink, None, 0, cap_end=False)
        _draw_closed_shape(d, head_x, ink, None, 0)

    elif style == "exclaim":
        # Expressive manga exclamation mark: plump rounded top tapering smoothly to sleek bottom + round dot
        taper = max(0.0, min(1.0, float(item.get("taper", 0.60))))
        top_r = s * (0.095 + 0.045 * taper)
        bot_r = s * (0.068 - 0.032 * taper)
        y_top = cy - h * 0.33
        y_bot = cy + h * 0.10
        spine = [(cx, y_top + (y_bot - y_top) * k / 24) for k in range(25)]
        spine_x = xform(spine)
        hw = [top_r * (1.0 - k / 24) ** 0.72 + bot_r * (k / 24) ** 0.72 for k in range(25)]
        dot_r = s * (0.082 + 0.020 * taper)
        dot_cy = cy + h * 0.31
        dot = xform([(cx + dot_r * cos(a), dot_cy + dot_r * sin(a)) for a in (2 * pi * i / 32 for i in range(33))])
        _draw_ribbon(d, spine_x, hw, ink, outline, ow, cap_start=True, cap_end=True)
        _draw_closed_shape(d, dot, ink, outline, ow)

    elif style == "question":
        # Smooth Bezier manga question mark with subtle G-pen stroke modulation (zero chewed edges)
        taper = max(0.0, min(1.0, float(item.get("taper", 0.45))))
        base_hw = max(2.2, s * float(item.get("stroke", 0.072)))
        c1 = _cubic_bezier(
            (cx - s * 0.21, cy - s * 0.21),
            (cx - s * 0.22, cy - s * 0.42),
            (cx + s * 0.22, cy - s * 0.43),
            (cx + s * 0.22, cy - s * 0.20),
            24,
        )
        c2 = _cubic_bezier(
            (cx + s * 0.22, cy - s * 0.20),
            (cx + s * 0.22, cy - s * 0.04),
            (cx + s * 0.01, cy - s * 0.02),
            (cx + s * 0.01, cy + s * 0.13),
            24,
        )
        curve_pts = xform(c1[:-1] + c2)
        hw = _taper_profile(len(curve_pts), base_hw, taper_start=0.28 * taper + 0.12, taper_end=0.45 * taper + 0.18, peak_pos=0.42)
        dot_r = s * 0.088
        dot = xform([(cx + s * 0.01 + dot_r * cos(a), cy + s * 0.33 + dot_r * sin(a)) for a in (2 * pi * i / 32 for i in range(33))])
        _draw_ribbon(d, curve_pts, hw, ink, outline, ow, cap_start=True, cap_end=True)
        _draw_closed_shape(d, dot, ink, outline, ow)

    elif style == "gloom":
        # Classic anime forehead dread lines: bold at top, cleanly tapering to needle-fine tips downward!
        count = max(3, min(10, int(item.get("count", 6))))
        taper = max(0.2, min(1.0, float(item.get("taper", 0.92))))
        base_hw = max(1.4, s * float(item.get("stroke", 0.026)))
        for i in range(count):
            u = i / (count - 1) - 0.5
            fx = cx + u * w * 0.80
            # Subtle organic length arch (middle slightly longer, gentle rng stagger if sketch > 0)
            arch = 1.0 - 0.22 * (u * 2.0) ** 2
            top_y = cy - h * (0.42 - 0.06 * (1.0 - arch) - rng.uniform(0.0, 0.05) * sk)
            bot_y = cy + h * (0.44 * arch - rng.uniform(0.0, 0.10) * sk)
            pts = xform([(fx, top_y + (bot_y - top_y) * k / 20) for k in range(21)])
            # Thick at top, smoothly tapering down to a sharp ink needle at bottom
            hw = [max(0.35, base_hw * ((1.0 - (k / 20) ** 1.25) * taper + (1.0 - taper))) for k in range(21)]
            _draw_ribbon(d, pts, hw, ink, outline if item.get("outline") else None, ow, cap_start=True, cap_end=False)

    elif style == "puff":
        # Completely redesigned classic manga snort/huff air-puff:
        # 2-3 clean, unified, gracefully fanning air-stream arcs that taper sharply at origin
        # and optionally curl smoothly at the outer tips (zero detached wrench heads!).
        count = max(2, min(3, int(item.get("count", 3))))
        spread = max(0.3, min(1.5, float(item.get("spread", 1.0))))
        curl = max(0.0, min(1.0, float(item.get("curl", 0.55))))
        base_hw = max(1.8, s * float(item.get("stroke", 0.044)))

        if count == 2:
            specs = ((-1.0, 0.84), (1.0, 0.84))
        else:
            specs = ((-1.0, 0.78), (0.0, 0.92), (1.0, 0.78))

        for sign_y, length in specs:
            x0 = cx - w * 0.38
            y0 = cy + sign_y * h * 0.04
            x3 = x0 + w * length * 0.80
            y3 = cy + sign_y * h * (0.28 * spread)
            if sign_y == 0.0:
                # Center swift straight-ish gust tapering both ends
                pts = _cubic_bezier(
                    (x0, y0), (x0 + w * 0.28, y0 - h * 0.02),
                    (x0 + w * 0.56, y0 + h * 0.01), (x0 + w * length * 0.86, y0), 28,
                )
                pts = xform(pts)
                hw = _taper_profile(len(pts), base_hw * 0.92, taper_start=0.88, taper_end=0.92, peak_pos=0.62)
                _draw_ribbon(d, pts, hw, ink, outline, ow, cap_start=False, cap_end=False)
            else:
                # Outer fanning gust curving smoothly outward into an integrated curl (when curl > 0)
                main_seg = _cubic_bezier(
                    (x0, y0),
                    (x0 + w * 0.25, y0 + sign_y * h * 0.04 * spread),
                    (x0 + w * 0.50, y0 + sign_y * h * 0.16 * spread),
                    (x3, y3),
                    24,
                )
                if curl > 0.08:
                    # Smooth continuous curl continuing tangent out of (x3, y3)
                    cr = s * (0.065 + 0.055 * curl)
                    c_seg = _cubic_bezier(
                        (x3, y3),
                        (x3 + cr * 1.45, y3 + sign_y * cr * 0.85),
                        (x3 + cr * 1.25, y3 + sign_y * cr * 2.15),
                        (x3 + cr * 0.05, y3 + sign_y * cr * 1.75),
                        20,
                    )
                    pts = xform(main_seg[:-1] + c_seg)
                    hw = _taper_profile(len(pts), base_hw, taper_start=0.88, taper_end=0.86, peak_pos=0.52)
                else:
                    pts = xform(main_seg)
                    hw = _taper_profile(len(pts), base_hw, taper_start=0.88, taper_end=0.90, peak_pos=0.65)
                _draw_ribbon(d, pts, hw, ink, outline, ow, cap_start=False, cap_end=False)

    elif style == "spark":
        # Smooth 4-point concave manga sparkle stars:
        #   sharp (0..1): inner concavity sharpness (0.2 plump cute ~ 0.85 sleek sharp)
        #   count (1..3): single hero star or classic trio
        sharp = max(0.1, min(0.92, float(item.get("sharp", 0.55))))
        count = max(1, min(3, int(item.get("count", 3))))
        # Concave diamond control pull toward center
        ctrl_k = 0.42 - 0.34 * sharp
        layout = [(-0.08, 0.10, 0.38), (0.30, -0.27, 0.20), (-0.34, -0.22, 0.11)][:count]
        if count == 1:
            layout = [(0.0, 0.0, 0.44)]
        for u, v, r_rel in layout:
            sx0, sy0 = cx + w * u, cy + h * v
            rx = w * r_rel * 0.72
            ry = h * r_rel
            top = (sx0, sy0 - ry)
            rgt = (sx0 + rx, sy0)
            bot = (sx0, sy0 + ry)
            lft = (sx0 - rx, sy0)
            s1 = _cubic_bezier(top, (sx0 + rx * ctrl_k, sy0 - ry * ctrl_k), (sx0 + rx * ctrl_k, sy0 - ry * ctrl_k), rgt, 18)
            s2 = _cubic_bezier(rgt, (sx0 + rx * ctrl_k, sy0 + ry * ctrl_k), (sx0 + rx * ctrl_k, sy0 + ry * ctrl_k), bot, 18)
            s3 = _cubic_bezier(bot, (sx0 - rx * ctrl_k, sy0 + ry * ctrl_k), (sx0 - rx * ctrl_k, sy0 + ry * ctrl_k), lft, 18)
            s4 = _cubic_bezier(lft, (sx0 - rx * ctrl_k, sy0 - ry * ctrl_k), (sx0 - rx * ctrl_k, sy0 - ry * ctrl_k), top, 18)
            pts = xform(s1[:-1] + s2[:-1] + s3[:-1] + s4)
            _draw_closed_shape(d, pts, ink, item.get("outline", None), ow)

    elif style == "shock":
        # Crisp lightning bolt with clean straight/slightly arched edges (no corner jitter!)
        jag = max(0.3, min(1.5, float(item.get("jag", 1.0))))
        thick = max(0.5, min(1.5, float(item.get("width", 1.0))))
        pts = [
            (cx + w * 0.13, cy - h * 0.46),
            (cx - w * 0.25 * jag, cy - h * 0.01),
            (cx + w * 0.02 * thick, cy - h * 0.02),
            (cx - w * 0.16, cy + h * 0.46),
            (cx + w * 0.26 * jag, cy - h * 0.10),
            (cx - w * 0.02 * thick, cy - h * 0.09),
        ]
        # Subdivide cleanly so smooth global `bend` arcs gracefully without any ripple
        sub = []
        closed = pts + [pts[0]]
        for p0, p1 in zip(closed, closed[1:]):
            for k in range(8):
                t = k / 8
                sub.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
        _draw_closed_shape(d, xform(sub), ink, outline, ow)

    elif style == "rays":
        # Three crisp manga emphasis spikes radiating cleanly
        count = max(2, min(5, int(item.get("count", 3))))
        spread = max(0.4, min(1.5, float(item.get("spread", 1.0))))
        for i in range(count):
            a = ((i / max(1, count - 1)) - 0.5) * 1.25 * spread
            pts = [
                (cx - w * 0.40, cy + h * a * 0.22),
                (cx + w * 0.43, cy + h * (a * 0.62 - 0.052)),
                (cx + w * 0.37, cy + h * (a * 0.62 + 0.058)),
            ]
            _draw_closed_shape(d, xform(pts), ink, item.get("outline", None), ow)

    elif style == "speed":
        count = max(4, min(16, int(item.get("count", 8))))
        for i in range(count):
            y0 = cy + h * ((i + 0.2 + rng.random() * 0.35 * sk) / count - 0.5)
            end_x = cx + w * (0.30 + rng.uniform(-0.12, 0.20) * (0.4 + sk * 0.6))
            pts = [(cx - w * 0.48 + (end_x - (cx - w * 0.48)) * k / 12, y0) for k in range(13)]
            pts = xform(pts)
            hw = _taper_profile(len(pts), max(1.0, h * 0.013), taper_start=0.92, taper_end=0.88, peak_pos=0.68)
            _draw_ribbon(d, pts, hw, ink, None, 0, cap_start=False, cap_end=False)

    elif style == "focus":
        fx_rel, fy_rel = item.get("focus_point", [0.5, 0.5])
        fcx = cx + (float(fx_rel) - 0.5) * w
        fcy = cy + (float(fy_rel) - 0.5) * h
        inner_r = float(item.get("inner", 0.34))
        n_rays = int(item.get("rays", 72))
        ray_w = max(1.2, s * float(item.get("ray_width", 0.012)))
        outer_span = hypot(w, h) * 0.72
        for k in range(n_rays):
            a = 2 * pi * (k + rng.uniform(-0.30, 0.30) * (0.4 + sk * 0.6)) / n_rays
            ux, uy = cos(a), sin(a)
            px_v, py_v = -uy, ux
            irx = w * inner_r * (1.0 + rng.uniform(-0.16, 0.20) * (0.5 + sk * 0.6))
            iry = h * inner_r * (1.0 + rng.uniform(-0.16, 0.20) * (0.5 + sk * 0.6))
            x_in, y_in = fcx + irx * ux, fcy + iry * uy
            x_out, y_out = fcx + outer_span * ux, fcy + outer_span * uy
            hw = ray_w * rng.uniform(0.48, 1.32)
            d.polygon([
                (x_in, y_in),
                (x_out + px_v * hw, y_out + py_v * hw),
                (x_out - px_v * hw, y_out - py_v * hw),
            ], fill=ink)
        clip = Image.new("L", layer.size, 0)
        ImageDraw.Draw(clip).rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], fill=255)
        a_ch = layer.getchannel("A")
        layer.putalpha(Image.composite(a_ch, Image.new("L", layer.size, 0), clip))

    elif style == "pulse":
        # Manga heartbeat / quivering spike waveform (Fig 1 bottom-right)
        base_hw = max(1.4, s * float(item.get("stroke", 0.032)))
        pts_raw = [
            (-0.44, 0.22), (-0.34, 0.10), (-0.26, 0.26), (-0.16, 0.08),
            (-0.08, 0.24), (0.04, -0.44), (0.14, 0.28), (0.24, -0.08),
            (0.32, 0.24), (0.42, 0.16),
        ]
        # Subdivide slightly for clean warp
        pts = []
        for (x0, y0), (x1, y1) in zip(pts_raw, pts_raw[1:]):
            for k in range(5):
                t = k / 5
                pts.append((cx + w * (x0 + (x1 - x0) * t), cy + h * (y0 + (y1 - y0) * t)))
        pts.append((cx + w * pts_raw[-1][0], cy + h * pts_raw[-1][1]))
        pts = xform(pts)
        hw = _taper_profile(len(pts), base_hw, taper_start=0.55, taper_end=0.70, peak_pos=0.52)
        _draw_ribbon(d, pts, hw, ink, outline, ow, cap_start=True, cap_end=True)

    elif style == "blush":
        # Classic manga diagonal blush hatch marks (///): crisp tapered G-pen strokes
        count = max(2, min(9, int(item.get("count", 5))))
        slant = float(item.get("slant", 0.35))
        taper = max(0.2, min(1.0, float(item.get("taper", 0.88))))
        base_hw = max(1.4, s * float(item.get("stroke", 0.032)))
        for i in range(count):
            u = 0.0 if count == 1 else (i / (count - 1) - 0.5)
            x_c = cx + u * w * 0.78
            # Middle lines slightly longer for natural cheek contour
            len_k = 1.0 - 0.26 * (u * 2.0) ** 2
            hy = h * 0.38 * len_k
            hx = hy * slant
            pts = xform([(x_c + hx * (1 - 2 * k / 16), cy - hy + 2 * hy * k / 16) for k in range(17)])
            hw = _taper_profile(len(pts), base_hw, taper_start=taper, taper_end=taper, power=0.65)
            _draw_ribbon(d, pts, hw, ink, item.get("outline", None), ow, cap_start=False, cap_end=False)

    elif style == "dizzy":
        # Smooth Archimedean spiral (@) for dizzy / confused manga expressions
        turns = max(1.2, min(4.5, float(item.get("turns", 2.5))))
        taper = max(0.0, min(1.0, float(item.get("taper", 0.72))))
        base_hw = max(1.6, s * float(item.get("stroke", 0.044)))
        steps = int(turns * 40)
        pts = []
        for k in range(steps + 1):
            t = k / steps
            a = t * turns * 2 * pi
            r = s * (0.04 + 0.40 * t)
            pts.append((cx + r * cos(a), cy + r * sin(a)))
        pts = xform(pts)
        hw = _taper_profile(len(pts), base_hw, taper_start=0.55 * taper, taper_end=0.88 * taper, peak_pos=0.65)
        _draw_ribbon(d, pts, hw, ink, outline, ow, cap_start=True, cap_end=taper < 0.6)

    elif style == "star":
        # Parametric N-pointed star (★ / ☆): points, inner_ratio (plump vs sharp), roundness, hollow
        points = max(4, min(10, int(item.get("points", 5))))
        inner = max(0.20, min(0.75, float(item.get("inner_ratio", 0.44))))
        hollow = bool(item.get("hollow", False))
        rot = -pi / 2
        verts = []
        for k in range(points * 2):
            a = rot + pi * k / points
            r = s * (0.45 if k % 2 == 0 else 0.45 * inner)
            verts.append((cx + r * cos(a), cy + r * sin(a)))
        sub = []
        closed = verts + [verts[0]]
        for p0, p1 in zip(closed, closed[1:]):
            for k in range(6):
                t = k / 6
                sub.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
        pts = xform(sub)
        if hollow:
            sw = max(2, round(s * float(item.get("stroke", 0.085))))
            if outline and ow > 0:
                _draw_closed_shape(d, pts, None, outline, sw * 0.5 + ow)
            _draw_closed_shape(d, pts, None, ink, sw * 0.5)
        else:
            _draw_closed_shape(d, pts, ink, outline, ow)

    elif style == "splash":
        # Fan of flying sweat/water droplets bursting outward (3-5 crisp plump teardrops)
        count = max(2, min(6, int(item.get("count", 4))))
        spread = max(0.4, min(1.5, float(item.get("spread", 1.0))))
        for i in range(count):
            u = 0.0 if count == 1 else (i / (count - 1) - 0.5)
            ang = u * 1.25 * spread
            dist = s * (0.24 + 0.10 * (1.0 - abs(u)))
            len_d = s * (0.36 - 0.07 * abs(u))
            rad_d = s * (0.105 - 0.020 * abs(u))
            dx, dy = cos(ang), sin(ang)
            px_v, py_v = -dy, dx
            x0 = cx - w * 0.24 + dx * dist
            y0 = cy + dy * dist
            tip_p = (x0 - dx * len_d * 0.52, y0 - dy * len_d * 0.52)
            bulb_c = (x0 + dx * len_d * 0.42, y0 + dy * len_d * 0.42)
            p_l = (bulb_c[0] + px_v * rad_d, bulb_c[1] + py_v * rad_d)
            p_r = (bulb_c[0] - px_v * rad_d, bulb_c[1] - py_v * rad_d)
            p_end = (bulb_c[0] + dx * rad_d, bulb_c[1] + dy * rad_d)
            s1 = _cubic_bezier(tip_p, (x0 + px_v * rad_d * 0.25, y0 + py_v * rad_d * 0.25), (p_l[0] - dx * rad_d * 0.5, p_l[1] - dy * rad_d * 0.5), p_l, 14)
            s2 = _cubic_bezier(p_l, (p_l[0] + dx * rad_d * 0.58, p_l[1] + dy * rad_d * 0.58), (p_end[0] + px_v * rad_d * 0.58, p_end[1] + py_v * rad_d * 0.58), p_end, 12)
            s3 = _cubic_bezier(p_end, (p_end[0] - px_v * rad_d * 0.58, p_end[1] - py_v * rad_d * 0.58), (p_r[0] + dx * rad_d * 0.58, p_r[1] + dy * rad_d * 0.58), p_r, 12)
            s4 = _cubic_bezier(p_r, (p_r[0] - dx * rad_d * 0.5, p_r[1] - dy * rad_d * 0.5), (x0 - px_v * rad_d * 0.25, y0 - py_v * rad_d * 0.25), tip_p, 14)
            drop_pts = xform(s1[:-1] + s2[:-1] + s3[:-1] + s4)
            _draw_closed_shape(d, drop_pts, ink, outline, max(1, round(ow * 0.65)))

    elif style == "scribble":
        # Classic manga tangled frustration scribble: continuous loose eccentric loops like furious pen strokes
        loops = max(4, min(10, int(item.get("loops", 6))))
        base_hw = max(1.6, s * float(item.get("stroke", 0.032)))
        steps = loops * 44
        pts = []
        for k in range(steps + 1):
            t = k / steps
            theta = t * loops * 2 * pi
            # Smoothly drifting center + varying ellipse radii creates authentic tangled yarn ball
            drift_a = t * 2 * pi * 1.15 + 0.5
            ox = w * 0.16 * cos(drift_a) + w * 0.07 * sin(drift_a * 2.3)
            oy = h * 0.13 * sin(drift_a * 1.3) + h * 0.06 * cos(drift_a * 2.1)
            rx_l = w * (0.19 + 0.08 * sin(t * pi * 3.1 + 0.4))
            ry_l = h * (0.17 + 0.07 * cos(t * pi * 2.7 + 1.1))
            pts.append((cx + ox + rx_l * cos(theta), cy + oy + ry_l * sin(theta)))
        pts = xform(pts)
        hw = _taper_profile(len(pts), base_hw, taper_start=0.72, taper_end=0.72, peak_pos=0.5)
        _draw_ribbon(d, pts, hw, ink, outline if item.get("outline") else None, max(1, round(ow * 0.6)), cap_start=False, cap_end=False)

    elif style == "arrow":
        # Clean curved manga pointer arrow with dedicated `arc` (-1..1) arch curvature + tangent-aligned arrowhead!
        head_size = max(0.15, min(0.50, float(item.get("head", 0.30))))
        arc = float(item.get("arc", 0.42))
        base_hw = max(1.8, s * float(item.get("stroke", 0.048)))
        p0 = (cx - w * 0.40, cy + h * 0.14 * arc)
        p1 = (cx - w * 0.10, cy - h * 0.32 * arc)
        p2 = (cx + w * 0.16, cy - h * 0.30 * arc)
        p3 = (cx + w * 0.38, cy + h * 0.08 * arc)
        shaft_raw = _cubic_bezier(p0, p1, p2, p3, 28)
        shaft = xform(shaft_raw)
        hw = _taper_profile(len(shaft), base_hw, taper_start=0.60, taper_end=0.18, peak_pos=0.75)
        # Align arrowhead wings to the exact end tangent of the curved shaft
        tip_p = shaft[-1]
        tx, ty = shaft[-1][0] - shaft[-4][0], shaft[-1][1] - shaft[-4][1]
        tl = max(1e-4, hypot(tx, ty))
        ux, uy = tx / tl, ty / tl
        nx, ny = -uy, ux
        hs = s * head_size
        w1_start = (tip_p[0] - ux * hs * 1.12 + nx * hs * 0.85, tip_p[1] - uy * hs * 1.12 + ny * hs * 0.85)
        w2_start = (tip_p[0] - ux * hs * 1.12 - nx * hs * 0.85, tip_p[1] - uy * hs * 1.12 - ny * hs * 0.85)
        wing_t = _cubic_bezier(w1_start, (tip_p[0] - ux * hs * 0.45 + nx * hs * 0.30, tip_p[1] - uy * hs * 0.45 + ny * hs * 0.30), tip_p, tip_p, 14)
        wing_b = _cubic_bezier(w2_start, (tip_p[0] - ux * hs * 0.45 - nx * hs * 0.30, tip_p[1] - uy * hs * 0.45 - ny * hs * 0.30), tip_p, tip_p, 14)
        hw_w = _taper_profile(len(wing_t), base_hw * 0.96, taper_start=0.72, taper_end=0.35, peak_pos=0.65)
        if outline and ow > 0:
            _draw_ribbon(d, shaft, [r + ow for r in hw], outline, None, 0)
            _draw_ribbon(d, wing_t, [r + ow for r in hw_w], outline, None, 0)
            _draw_ribbon(d, wing_b, [r + ow for r in hw_w], outline, None, 0)
        _draw_ribbon(d, shaft, hw, ink, None, 0)
        _draw_ribbon(d, wing_t, hw_w, ink, None, 0, cap_start=False)
        _draw_ribbon(d, wing_b, hw_w, ink, None, 0, cap_start=False)

    else:
        raise ValueError("未知装饰 " + style)
