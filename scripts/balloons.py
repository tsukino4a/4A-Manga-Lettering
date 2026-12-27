"""Unified mathematical parametric manga balloon engine.

All comic balloons (ovals, circles, capsules, rectangles, N-gons, clouds, trembles,
concave burst spikes, dark-bordered shout bubbles, etc.) are unified under a single
4-layer mathematical pipeline:
  1. Base geometry:
       - `sides == 0`: Lamé Superellipse |x|^p + |y|^p = 1 (`superness` = p: 2=oval/circle, 4.5=capsule, 32=rect)
       - `sides >= 3`: Regular N-gon with `poly_rot` angle and smooth Bezier `corner` rounding (0=sharp, 1=round)
  2. Polar edge modulation (`wave_mode`):
       - `none`    : pure smooth geometry
       - `organic` : gentle hand-drawn irregularity (`amp`)
       - `cloud`   : convex scalloped cloud arcs (`freq`, `amp`, `sharpness`)
       - `tremble` : fine shivering wave (`freq`, `amp`)
       - `spike`   : dramatic concave manga burst spikes (`freq`, `amp`, `concave`, `irregular`)
  3. Unified 2D deformation (`warp.py`):
       - `bulge`, `taper_x`, `taper_y`, `bend`, `lean`, `asym`, `pull`
  4. Orthogonal visual skin:
       - `paper` / `paper_alpha`, `ink` / `line` / `line_style` (`solid`, `ink`, `dashed`, `double`, `none`)
       - `outer_halo` + `outer_halo_color` + `outer_ink` (classic black-bubble white buffer + outer thin ink ring)
       - `glow` + `glow_color` + `glow_alpha` (soft atmospheric halo / dark drop-glow)
"""
from math import atan2, cos, hypot, pi, radians, sin
import random
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageOps

import warp as warp_mod

# Presets are simply named parameter recipes over the unified math model
BALLOON_PRESETS = {
    "speech": dict(
        sides=0, superness=2.0, wave_mode="organic", amp=0.022,
        line_style="ink", line=0.009, paper_alpha=1.0, tail_style="curve",
    ),
    "oval": dict(
        sides=0, superness=2.0, wave_mode="none",
        line_style="solid", line=0.0055, paper_alpha=1.0, tail_style="curve",
    ),
    "polygon": dict(
        sides=6, poly_rot=30.0, corner=0.04, wave_mode="none",
        line_style="solid", line=0.0065, paper_alpha=1.0, tail_style="sharp",
    ),
    "caption": dict(
        sides=4, poly_rot=45.0, corner=0.0, wave_mode="none",
        line_style="solid", line=0.0045, paper_alpha=0.86, tail_style="none",
    ),
    "tag": dict(
        sides=0, superness=5.2, wave_mode="none",
        line_style="solid", line=0.0055, paper_alpha=0.92, tail_style="none",
    ),
    "radio": dict(
        sides=0, superness=5.0, wave_mode="none",
        line_style="solid", line=0.007, paper_alpha=1.0, tail_style="radio",
    ),
    "thought": dict(
        sides=0, superness=2.0, wave_mode="cloud", freq=14, amp=0.105, sharpness=2.8,
        line_style="ink", line=0.009, paper_alpha=1.0, tail_style="thought",
    ),
    "whisper": dict(
        sides=0, superness=2.0, wave_mode="organic", amp=0.018,
        line_style="dashed", line=0.006, paper_alpha=1.0, tail_style="curve",
    ),
    "tremble": dict(
        sides=0, superness=2.0, wave_mode="tremble", freq=24, amp=0.032,
        line_style="ink", line=0.0085, paper_alpha=1.0, tail_style="curve",
    ),
    "shout": dict(
        sides=0, superness=2.0, wave_mode="spike", freq=20, amp=0.22, concave=0.42, irregular=0.45,
        line_style="solid", line=0.014, paper_alpha=1.0, tail_style="sharp",
    ),
    "burst": dict(
        sides=0, superness=2.0, wave_mode="spike", freq=11, amp=0.34, concave=0.72, irregular=0.58,
        line_style="solid", line=0.012, paper_alpha=1.0, tail_style="sharp",
    ),
    "dark": dict(
        sides=0, superness=2.0, wave_mode="spike", freq=16, amp=0.16, concave=0.48, irregular=0.50,
        line_style="none", line=0.008, paper_alpha=0.96, tail_style="sharp",
        invert_fill=True, glow=0.09, glow_alpha=0.50,
    ),
    "double": dict(
        sides=0, superness=2.0, wave_mode="organic", amp=0.016,
        line_style="double", line=0.0065, paper_alpha=1.0, tail_style="curve",
    ),
    "flash": dict(
        sides=0, superness=2.0, wave_mode="none", special="flash",
        line_style="none", line=0.0052, paper_alpha=0.96, tail_style="none",
    ),
    "mist": dict(
        sides=0, superness=2.0, wave_mode="none", special="mist",
        line_style="none", line=0.0, paper_alpha=0.92, tail_style="none",
    ),
    "aside": dict(
        sides=0, superness=2.0, wave_mode="none", special="aside",
        line_style="none", line=0.0, paper_alpha=1.0, tail_style="none",
    ),
    "custom": dict(
        sides=0, superness=2.0, wave_mode="none",
        line_style="solid", line=0.007, paper_alpha=1.0, tail_style="curve",
    ),
}

STYLES = set(BALLOON_PRESETS.keys())
NO_TAIL_STYLES = {"caption", "aside", "flash", "mist", "tag"}
JOINABLE_STYLES = STYLES - {"aside", "flash", "mist", "double"}


def _rgba(color, alpha=1.0):
    rgb = ImageColor.getrgb(color)
    return (*rgb, max(0, min(255, round(255 * float(alpha)))))


def resolve_balloon_cfg(style, item):
    """Merge preset recipe with any explicit mathematical overrides in `item`."""
    if style not in BALLOON_PRESETS:
        raise ValueError(f"未知气泡样式: {style}")
    cfg = dict(BALLOON_PRESETS[style])
    override_keys = (
        "sides", "poly_rot", "corner", "superness", "wave_mode",
        "freq", "amp", "sharpness", "concave", "irregular",
        "line_style", "line", "paper_alpha", "tail_style",
        "outer_halo", "outer_halo_color", "outer_ink", "outer_ink_width",
        "glow", "glow_color", "glow_alpha", "invert_fill",
    )
    for k in override_keys:
        if k in item and item[k] is not None:
            cfg[k] = item[k]
    return cfg


def _soft_ellipse(size, box, color, alpha_f, blur_r):
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=max(0, min(255, round(255 * alpha_f))))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(1.0, blur_r)))
    img = Image.new("RGBA", size, (*ImageColor.getrgb(color), 0))
    img.putalpha(mask)
    return img


def _sdf_dilate_mask(mask_l, radius_px):
    """Smooth circular isotropic mask dilation approximated via Gaussian SDF threshold (pure Pillow)."""
    r = float(radius_px)
    if r <= 0.5:
        return mask_l
    # Iterated blur+threshold keeps smooth circular joins even at large halo widths without square artifacts
    cur = mask_l
    rem = r
    while rem > 0.5:
        step = min(rem, 9.0)
        blur = cur.filter(ImageFilter.GaussianBlur(radius=max(1.0, step * 0.88)))
        # Map soft blur tail near threshold to crisp antialiased edge
        lo, hi = 28, 72
        span = max(1, hi - lo)
        cur = blur.point(lambda v: 0 if v <= lo else (255 if v >= hi else round(255 * (v - lo) / span)))
        rem -= step
    return cur


def _ink_stroke(draw, points, ink, width, dotted=False):
    for k, (a, b) in enumerate(zip(points, points[1:])):
        if dotted and k % 10 >= 6:
            continue
        scale = 1.0 + 0.18 * sin(k * 0.114) + 0.08 * cos(k * 0.241)
        draw.line([a, b], fill=ink, width=max(1, round(width * scale)))


def _superellipse_r(a, superness):
    p = max(0.4, min(60.0, float(superness)))
    ca = abs(cos(a))
    sa = abs(sin(a))
    val = (ca ** p) + (sa ** p)
    return (val ** (-1.0 / p)) if val > 1e-12 else 1.0


def _regular_polygon_pts(cx, cy, w, h, sides, poly_rot_deg, corner, samples_per_side=28):
    """Generate a smooth regular N-gon (fitted to w x h) with controllable Bezier corner rounding."""
    n = max(3, int(sides))
    rot = radians(float(poly_rot_deg))
    # Compute unit vertices and normalize bounding box to exactly fill w x h
    raw = [(cos(rot + 2 * pi * i / n), sin(rot + 2 * pi * i / n)) for i in range(n)]
    xs, ys = zip(*raw)
    sx = (w * 0.5) / max(1e-4, max(abs(min(xs)), abs(max(xs))))
    sy = (h * 0.5) / max(1e-4, max(abs(min(ys)), abs(max(ys))))
    verts = [(cx + x * sx, cy + y * sy) for x, y in raw]

    c_frac = max(0.0, min(0.48, float(corner) * 0.48))
    pts = []
    for i in range(n):
        p_prev = verts[(i - 1) % n]
        p_curr = verts[i]
        p_next = verts[(i + 1) % n]
        if c_frac < 0.005:
            # Sharp polygon edge subdivided so warp/bend/tail splice smoothly
            for k in range(samples_per_side):
                t = k / samples_per_side
                pts.append((p_curr[0] + (p_next[0] - p_curr[0]) * t, p_curr[1] + (p_next[1] - p_curr[1]) * t))
        else:
            q_in = (p_curr[0] + (p_prev[0] - p_curr[0]) * c_frac, p_curr[1] + (p_prev[1] - p_curr[1]) * c_frac)
            q_out = (p_curr[0] + (p_next[0] - p_curr[0]) * c_frac, p_curr[1] + (p_next[1] - p_curr[1]) * c_frac)
            # Quadratic Bezier corner arc
            c_steps = max(8, samples_per_side // 2)
            for k in range(c_steps):
                t = k / c_steps
                mt = 1.0 - t
                pts.append((
                    mt * mt * q_in[0] + 2 * mt * t * p_curr[0] + t * t * q_out[0],
                    mt * mt * q_in[1] + 2 * mt * t * p_curr[1] + t * t * q_out[1],
                ))
            # Straight segment to next corner start
            p_next2 = verts[(i + 2) % n]
            next_in = (p_next[0] + (p_curr[0] - p_next[0]) * c_frac, p_next[1] + (p_curr[1] - p_next[1]) * c_frac)
            e_steps = max(6, samples_per_side // 2)
            for k in range(e_steps):
                t = k / e_steps
                pts.append((q_out[0] + (next_in[0] - q_out[0]) * t, q_out[1] + (next_in[1] - q_out[1]) * t))
    pts.append(pts[0])
    return pts


def _concave_spike_pts(cx, cy, w, h, cfg, rng):
    """Build dramatic manga burst/shout spikes with concave inward-curved valleys (matches Fig 4 & Fig 6)."""
    n_spikes = max(5, int(cfg.get("freq", 14)))
    amp = float(cfg.get("amp", 0.24))
    concave = max(0.0, min(0.95, float(cfg.get("concave", 0.55))))
    irreg = max(0.0, min(0.95, float(cfg.get("irregular", 0.48))))
    superness = float(cfg.get("superness", 2.0))
    phase = rng.random() * 2 * pi

    angles = []
    for k in range(n_spikes):
        jitter = rng.uniform(-0.34, 0.34) * irreg * (2 * pi / n_spikes)
        angles.append(phase + 2 * pi * k / n_spikes + jitter)
    angles.sort()

    # Alternate outer tips and inner valleys; connect each tip -> valley -> tip via concave quadratic Bezier
    tips = []
    valleys = []
    for k in range(n_spikes):
        a_tip = angles[k]
        a_next = angles[(k + 1) % n_spikes] + (2 * pi if k == n_spikes - 1 else 0.0)
        a_val = 0.5 * (a_tip + a_next) + rng.uniform(-0.12, 0.12) * irreg * (a_next - a_tip)

        rb_t = _superellipse_r(a_tip, superness)
        rb_v = _superellipse_r(a_val, superness)
        r_tip = rb_t * (0.95 + amp * (0.55 + rng.uniform(0.0, 0.95) * irreg))
        r_val = rb_v * (0.88 - amp * (0.45 + rng.uniform(-0.15, 0.25) * irreg))
        tips.append((cx + w * 0.5 * r_tip * cos(a_tip), cy + h * 0.5 * r_tip * sin(a_tip)))
        valleys.append((cx + w * 0.5 * r_val * cos(a_val), cy + h * 0.5 * r_val * sin(a_val)))

    pts = []
    steps = 10
    for k in range(n_spikes):
        t0 = tips[k]
        v0 = valleys[k]
        t1 = tips[(k + 1) % n_spikes]
        # Pull control point inward toward center along valley direction for authentic curved manga spikes
        ctrl1 = (
            v0[0] * (0.65 + 0.25 * concave) + t0[0] * (0.35 - 0.25 * concave),
            v0[1] * (0.65 + 0.25 * concave) + t0[1] * (0.35 - 0.25 * concave),
        )
        ctrl2 = (
            v0[0] * (0.65 + 0.25 * concave) + t1[0] * (0.35 - 0.25 * concave),
            v0[1] * (0.65 + 0.25 * concave) + t1[1] * (0.35 - 0.25 * concave),
        )
        # Concave inward curve from tip t0 -> valley v0
        for s_i in range(steps):
            u = s_i / steps
            mu = 1.0 - u
            px = mu * mu * t0[0] + 2 * mu * u * (ctrl1[0] * (1 - 0.25 * concave) + cx * 0.25 * concave) + u * u * v0[0]
            py = mu * mu * t0[1] + 2 * mu * u * (ctrl1[1] * (1 - 0.25 * concave) + cy * 0.25 * concave) + u * u * v0[1]
            pts.append((px, py))
        # Concave outward sweep from valley v0 -> next tip t1
        for s_i in range(steps):
            u = s_i / steps
            mu = 1.0 - u
            px = mu * mu * v0[0] + 2 * mu * u * (ctrl2[0] * (1 - 0.25 * concave) + cx * 0.25 * concave) + u * u * t1[0]
            py = mu * mu * v0[1] + 2 * mu * u * (ctrl2[1] * (1 - 0.25 * concave) + cy * 0.25 * concave) + u * u * t1[1]
            pts.append((px, py))
    pts.append(pts[0])
    return pts


def _attach_tail(pts, tip, tail_style, w, h):
    """Splice a clean speech/sharp/radio/drop tail into ANY closed polygon contour at closest perimeter point."""
    if not tip or tail_style in ("none", "thought"):
        return pts
    ring = pts[:-1] if len(pts) > 2 and pts[0] == pts[-1] else list(pts)
    n = len(ring)
    best_i = min(range(n), key=lambda i: hypot(ring[i][0] - tip[0], ring[i][1] - tip[1]))

    # Choose angular gap proportional to polygon resolution
    gap = max(2, round(n * (0.022 if tail_style == "radio" else 0.036)))
    p_start = ring[(best_i - gap) % n]
    p_end = ring[(best_i + gap) % n]
    ordered = [ring[(best_i + gap + k) % n] for k in range(n - 2 * gap + 1)]
    # ordered starts at p_end and ends at p_start

    if tail_style == "radio":
        mid_x, mid_y = (p_start[0] + p_end[0]) * 0.5, (p_start[1] + p_end[1]) * 0.5
        vx, vy = tip[0] - mid_x, tip[1] - mid_y
        vlen = max(1.0, hypot(vx, vy))
        nx, ny = -vy / vlen, vx / vlen
        if (p_start[0] - mid_x) * nx + (p_start[1] - mid_y) * ny < 0:
            nx, ny = -nx, -ny
        zig = min(w, h) * 0.13
        bw = min(w, h) * 0.042
        k1x, k1y = mid_x + vx * 0.48 + nx * zig, mid_y + vy * 0.48 + ny * zig
        k2x, k2y = mid_x + vx * 0.46 - nx * zig * 0.55, mid_y + vy * 0.46 - ny * zig * 0.55
        k1_out = (k1x + nx * bw * 0.9, k1y + ny * bw * 0.9)
        k2_out = (k2x + nx * bw * 1.1 + vx * 0.05, k2y + ny * bw * 1.1 + vy * 0.05)
        k2_in = (k2x - nx * bw * 0.7, k2y - ny * bw * 0.7)
        k1_in = (k1x - nx * bw * 1.1 - vx * 0.05, k1y - ny * bw * 1.1 - vy * 0.05)
        return ordered + [k1_out, k2_out, tip, k2_in, k1_in, ordered[0]]

    if tail_style == "sharp":
        return ordered + [tip, ordered[0]]

    if tail_style == "drop":
        # Soft S-curved teardrop tail (Fig 2 top-center soft balloon)
        def scurve(p, q, bow):
            dx, dy = q[0] - p[0], q[1] - p[1]
            return [(p[0] + t * dx - bow * dy * sin(t * pi), p[1] + t * dy + bow * dx * sin(t * pi))
                    for t in (i / 24 for i in range(1, 25))]
        return ordered + scurve(p_start, tip, 0.16) + scurve(tip, p_end, -0.10) + [ordered[0]]

    # Default "curve": classic curved manga speech tail
    def curve(p, q, bow):
        x, y = q[0] - p[0], q[1] - p[1]
        return [(p[0] + t * x - bow * y * t * (1 - t), p[1] + t * y + bow * x * t * (1 - t))
                for t in (i / 28 for i in range(1, 29))]
    return ordered + curve(p_start, tip, 0.30) + curve(tip, p_end, -0.18) + [ordered[0]]


def balloon_pts(style, w, h, center, tip, rng, item=None):
    """Unified parametric contour generator for any balloon style or custom math recipe."""
    item = item or {}
    cfg = resolve_balloon_cfg(style, item)
    cx, cy = center
    sides = int(cfg.get("sides", 0))
    wave_mode = cfg.get("wave_mode", "none")

    if tip and cfg.get("tail_style") != "thought":
        dx, dy = tip[0] - cx, tip[1] - cy
        if hypot(2 * dx / max(1.0, w), 2 * dy / max(1.0, h)) < 1.02:
            raise ValueError("tail 必须落在气泡轮廓外")

    if wave_mode == "spike":
        pts = _concave_spike_pts(cx, cy, w, h, cfg, rng)
    elif sides >= 3:
        pts = _regular_polygon_pts(
            cx, cy, w, h, sides,
            cfg.get("poly_rot", 30.0 if sides == 6 else (45.0 if sides == 4 else -90.0)),
            cfg.get("corner", 0.04),
        )
    else:
        # Unified Lamé Superellipse + polar wave modulation
        superness = float(cfg.get("superness", 2.0))
        phase = rng.random() * 2 * pi
        amp = float(cfg.get("amp", 0.0))
        freq = float(cfg.get("freq", 14))
        sharp = float(cfg.get("sharpness", 2.8))
        n = 360
        pts = []
        for k in range(n + 1):
            a = 2 * pi * k / n
            r = _superellipse_r(a, superness)
            if wave_mode == "organic":
                r *= (0.975 + amp * (0.75 * sin(3 * a + phase) + 0.55 * cos(5 * a) + 0.18 * sin(9 * a + phase)))
            elif wave_mode == "cloud":
                r *= (1.0 - amp * (abs(sin(0.5 * freq * a + phase)) ** sharp) + 0.018 * cos(4 * a))
            elif wave_mode == "tremble":
                r *= (0.97 + amp * sin(freq * a + phase) + amp * 0.42 * cos((freq * 1.7) * a))
            pts.append((cx + w * 0.5 * r * cos(a), cy + h * 0.5 * r * sin(a)))
        pts[-1] = pts[0]

    # Apply shared 2D envelope warp + free handle pulls if specified
    w_cfg = warp_mod._extract_warp(item, rng=None, default_sketch=0.0)
    if w_cfg:
        pts = warp_mod.deform_pts(pts, cx, cy, w, h, **w_cfg)
        pts[-1] = pts[0]

    if tip:
        pts = _attach_tail(pts, tip, cfg.get("tail_style", "curve"), w, h)
    return pts


def _thought_dots(draw, w, h, center, tip, fill_rgba, ink, width):
    cx, cy = center
    dx, dy = tip[0] - cx, tip[1] - cy
    angle = atan2(dy / h, dx / w)
    x, y = cx + w / 2 * cos(angle), cy + h / 2 * sin(angle)
    length = hypot(tip[0] - x, tip[1] - y)
    for t, scale in ((0.29, 1.0), (0.67, 0.68), (1.0, 0.4)):
        r = min(0.06 * min(w, h), length * 0.14) * scale
        u, v = x + (tip[0] - x) * t, y + (tip[1] - y) * t
        draw.ellipse((u - r, v - r, u + r, v + r), fill=fill_rgba, outline=ink, width=width)


def _flash_balloon(layer, w, h, center, ink, paper, alpha, rng, item):
    cx, cy = center
    rx, ry = w / 2, h / 2
    pad = min(w, h) * 0.12
    layer.alpha_composite(_soft_ellipse(
        layer.size, [cx - rx - pad, cy - ry - pad, cx + rx + pad, cy + ry + pad],
        paper, alpha, max(2.0, min(w, h) * 0.14),
    ))
    samples = 720
    cum = [0.0]
    pts_e = [(rx * cos(2 * pi * i / samples), ry * sin(2 * pi * i / samples)) for i in range(samples + 1)]
    for i in range(samples):
        cum.append(cum[-1] + hypot(pts_e[i + 1][0] - pts_e[i][0], pts_e[i + 1][1] - pts_e[i][1]))
    total_len = cum[-1]
    n_rays = int(item.get("rays", max(64, min(92, round(total_len / max(12.0, min(w, h) * 0.048))))))
    ray_base = max(0.8, min(w, h) * float(item.get("ray_width", 0.0052)))
    ray_len = float(item.get("ray_len", 0.44))
    spikes = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(spikes)
    idx = 0
    for k in range(n_rays):
        target = total_len * ((k + rng.uniform(-0.18, 0.18)) % n_rays) / n_rays
        if cum[idx] > target:
            idx = 0
        while idx < samples - 1 and cum[idx + 1] < target:
            idx += 1
        a = 2 * pi * idx / samples
        ex, ey = rx * cos(a), ry * sin(a)
        dist = hypot(ex, ey)
        dx, dy = ex / dist, ey / dist
        px_v, py_v = -dy, dx
        r_in = rng.uniform(0.96, 1.06)
        span = min(w, h) * ray_len * (rng.uniform(0.75, 1.05) if k % 3 else rng.uniform(1.0, 1.25))
        x_in, y_in = cx + ex * r_in, cy + ey * r_in
        hw = ray_base * rng.uniform(0.7, 1.1)
        sd.polygon([
            (x_in - px_v * hw, y_in - py_v * hw),
            (x_in + px_v * hw, y_in + py_v * hw),
            (x_in + dx * span, y_in + dy * span),
        ], fill=ink)
    layer.alpha_composite(spikes)
    layer.alpha_composite(_soft_ellipse(
        layer.size, [cx - rx * 0.95, cy - ry * 0.95, cx + rx * 0.95, cy + ry * 0.95],
        paper, alpha, max(1.5, min(w, h) * 0.07),
    ))


def _apply_skin_layers(layer, pts, cfg, w, h, ink, paper, alpha, width):
    """Render orthogonal skin: optional soft glow -> SDF outer_halo & outer_ink -> main fill -> border stroke."""
    min_dim = min(w, h)
    invert_fill = bool(cfg.get("invert_fill", False))
    fill_color = ink if invert_fill else paper
    stroke_color = paper if invert_fill else ink
    line_style = cfg.get("line_style", "solid")

    glow = float(cfg.get("glow", 0.0) or 0.0)
    outer_halo = float(cfg.get("outer_halo", 0.0) or 0.0)
    outer_ink = cfg.get("outer_ink")

    # Build crisp body silhouette mask when glow or outer_halo/outer_ink is needed
    if glow > 0 or outer_halo > 0 or outer_ink:
        mask = Image.new("L", layer.size, 0)
        ImageDraw.Draw(mask).polygon(pts, fill=255)

        if glow > 0:
            g_rad = max(2.0, min_dim * glow)
            g_col = cfg.get("glow_color", fill_color)
            g_alpha = float(cfg.get("glow_alpha", 0.55))
            g_mask = mask.filter(ImageFilter.GaussianBlur(radius=g_rad)).point(lambda v: round(v * g_alpha))
            g_img = Image.new("RGBA", layer.size, (*ImageColor.getrgb(g_col), 0))
            g_img.putalpha(g_mask)
            layer.alpha_composite(g_img)

        if outer_halo > 0 or outer_ink:
            halo_px = max(2.0, min_dim * (outer_halo if outer_halo > 0 else 0.032))
            halo_mask = _sdf_dilate_mask(mask, halo_px)
            if outer_ink:
                oi_w = max(1.5, min_dim * float(cfg.get("outer_ink_width", 0.012)))
                oi_mask = _sdf_dilate_mask(halo_mask, oi_w)
                oi_img = Image.new("RGBA", layer.size, (*ImageColor.getrgb(outer_ink), 0))
                oi_img.putalpha(oi_mask)
                layer.alpha_composite(oi_img)
            h_col = cfg.get("outer_halo_color", "#ffffff")
            h_img = Image.new("RGBA", layer.size, (*ImageColor.getrgb(h_col), 0))
            h_img.putalpha(halo_mask)
            layer.alpha_composite(h_img)

    d = ImageDraw.Draw(layer)
    d.polygon(pts, fill=_rgba(fill_color, alpha))
    if line_style == "none" or width <= 0:
        return
    if line_style == "dashed":
        _ink_stroke(d, pts, stroke_color, width, dotted=True)
    elif line_style == "ink":
        _ink_stroke(d, pts, stroke_color, width, dotted=False)
    else:
        # "solid" or "double" inner pass: crisp uniform manga line
        d.line(pts, fill=stroke_color, width=max(1, width), joint="curve")


def draw_balloon(layer, style, w, h, center, tip, ink, paper, width, rng, alpha, item):
    """Draw any balloon (preset or custom parametric) onto `layer`."""
    item = item or {}
    cfg = resolve_balloon_cfg(style, item)
    special = cfg.get("special")
    if special == "aside":
        return
    cx, cy = center
    if special == "flash":
        _flash_balloon(layer, w, h, center, ink, paper, alpha, rng, item)
        return
    if special == "mist":
        pad = min(w, h) * 0.10
        layer.alpha_composite(_soft_ellipse(
            layer.size, [cx - w / 2 - pad, cy - h / 2 - pad, cx + w / 2 + pad, cy + h / 2 + pad],
            paper, alpha, max(3.0, min(w, h) * 0.16),
        ))
        return

    edge = item.get("edge")
    if edge in ("left", "right", "top", "bottom"):
        shift = {"left": (-w * 0.35, 0), "right": (w * 0.35, 0), "top": (0, -h * 0.35), "bottom": (0, h * 0.35)}[edge]
        bw = w * (1.75 if edge in ("left", "right") else 1.0)
        bh = h * (1.75 if edge in ("top", "bottom") else 1.0)
        pts = balloon_pts(style, bw, bh, (cx + shift[0], cy + shift[1]), None, rng, item)
        raw = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        _apply_skin_layers(raw, pts, cfg, w, h, ink, paper, alpha, width)
        clip = Image.new("L", layer.size, 0)
        l = 0 if edge != "left" else round(cx - w / 2)
        r = layer.width if edge != "right" else round(cx + w / 2)
        t = 0 if edge != "top" else round(cy - h / 2)
        b = layer.height if edge != "bottom" else round(cy + h / 2)
        ImageDraw.Draw(clip).rectangle([l, t, r, b], fill=255)
        raw.putalpha(Image.composite(raw.getchannel("A"), Image.new("L", layer.size, 0), clip))
        layer.alpha_composite(raw)
        return

    if cfg.get("line_style") == "double":
        gap = max(width * 2.4, min(w, h) * 0.032)
        outer_pts = balloon_pts(style, w + gap * 2, h + gap * 2, center, None, random.Random(rng.randint(1, 99999)), item)
        outer_cfg = dict(cfg, line_style="ink")
        _apply_skin_layers(layer, outer_pts, outer_cfg, w, h, ink, paper, alpha, max(1, round(width * 0.8)))

    pts = balloon_pts(style, w, h, center, tip, rng, item)
    _apply_skin_layers(layer, pts, cfg, w, h, ink, paper, alpha, width)
    if tip and cfg.get("tail_style") == "thought":
        d = ImageDraw.Draw(layer)
        _thought_dots(d, w, h, center, tip, _rgba(paper, alpha), ink, width)
