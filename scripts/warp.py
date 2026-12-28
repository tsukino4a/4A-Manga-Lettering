"""Unified 2D vector deformation engine (Envelope Warp + Smooth Handle Pull).

Shared by both parametric manga balloons and vector symbols.
All transforms are C-infinity smooth (zero high-frequency jitter or self-intersecting artifacts):
  - aspect:   horizontal/vertical width ratio (0.4 .. 2.2)
  - lean:     dynamic shear tilt (-1.0 .. 1.0)
  - bend:     dramatic arc bend (-1.0 .. 1.0)
  - bulge:    center inflate (>0) or waist pinch/squeeze (<0) (-1.0 .. 1.0)
  - taper_x:  left-vs-right perspective distortion (-1.0 .. 1.0)
  - taper_y:  top-vs-bottom perspective distortion (-1.0 .. 1.0)
  - asym:     smooth left-right organic fullness asymmetry (-1.0 .. 1.0)
  - pull:     free-form handle pulls [[ux, uy, dx, dy], ...] or [[ux, uy, dx, dy, radius], ...]
              in normalized local box coords (ux, uy in [-1, 1], center=(0,0)), smoothly dragging
              nearby vector curves like clay / Photoshop Puppet Warp.
"""
from math import exp, hypot, tanh
from PIL import ImageColor


def rgba(color, alpha=1.0):
    """Convert color string + float alpha [0..1] into an (R, G, B, A) tuple."""
    rgb = ImageColor.getrgb(color)
    return (*rgb, max(0, min(255, round(255 * float(alpha)))))


def extract_warp(item, rng=None, default_sketch=0.0):
    """Extract warp parameters from a layout item dict."""
    if not item:
        return {}
    keys = ("aspect", "lean", "bend", "bulge", "taper_x", "taper_y", "asym", "pull")
    cfg = {k: item[k] for k in keys if k in item and item[k] is not None}
    # Optional mild low-frequency sketch only when explicit controls are omitted
    sk = float(item.get("sketch", default_sketch))
    if sk > 0 and rng is not None:
        cfg.setdefault("lean", rng.uniform(-0.22, 0.22) * sk)
        cfg.setdefault("bend", rng.uniform(-0.22, 0.22) * sk)
        cfg.setdefault("asym", rng.uniform(-0.28, 0.28) * sk)
    return cfg


def deform_pts(pts, cx, cy, w, h, *, aspect=1.0, lean=0.0, bend=0.0,
               bulge=0.0, taper_x=0.0, taper_y=0.0, asym=0.0, pull=None):
    """Apply smooth high-impact envelope warp + free handle pulls to 2D points around (cx, cy)."""
    hw = max(1.0, w * 0.5)
    hh = max(1.0, h * 0.5)
    sx = max(0.40, min(2.2, float(aspect)))
    sy = 1.0 / (sx ** 0.35) if sx > 1.0 else 1.0
    lean = float(lean)
    bend = float(bend)
    bulge = max(-0.95, min(1.2, float(bulge)))
    taper_x = max(-0.95, min(0.95, float(taper_x)))
    taper_y = max(-0.95, min(0.95, float(taper_y)))
    asym = float(asym)

    # Normalize handle pulls: each entry is [ux, uy, dx, dy] or [ux, uy, dx, dy, radius]
    handles = []
    if pull:
        for h_spec in pull:
            if len(h_spec) >= 4:
                ux, uy, pdx, pdy = float(h_spec[0]), float(h_spec[1]), float(h_spec[2]), float(h_spec[3])
                rad = float(h_spec[4]) if len(h_spec) >= 5 else 0.72
                handles.append((ux, uy, pdx, pdy, max(0.18, rad)))

    out = []
    for px, py in pts:
        # Normalized local coords in roughly [-1, 1]
        u = ((px - cx) * sx) / hw
        v = ((py - cy) * sy) / hh

        # 1. Smooth asymmetry
        if asym:
            u = u * (1.0 + asym * 0.28 * tanh(u * 1.3))
            v = v * (1.0 + asym * 0.12 * tanh(u * 1.1))

        # 2. Bulge (>0 balloon inflate) / Squeeze (<0 waist pinch)
        if bulge:
            r2 = min(2.5, u * u + v * v)
            # Smooth Gaussian radial push/pull strongest near center-mid, gentle near far corners
            radial = 1.0 + bulge * 0.52 * exp(-0.55 * r2)
            # Also pinch/expand waist along horizontal cross-section for dramatic manga squash/inflate
            waist = 1.0 + bulge * 0.36 * exp(-1.6 * v * v)
            u = u * waist
            v = v * radial

        # 3. Perspective taper (Illustrator Horizontal / Vertical Distortion)
        #    taper_y > 0 widens top (v<0) and narrows bottom (v>0); < 0 widens bottom
        if taper_y:
            scale_u = max(0.22, 1.0 - taper_y * 0.58 * max(-1.2, min(1.2, v)))
            u = u * scale_u
        #    taper_x > 0 widens right (u>0) and narrows left (u<0)
        if taper_x:
            scale_v = max(0.22, 1.0 + taper_x * 0.58 * max(-1.2, min(1.2, u)))
            v = v * scale_v

        # 4. Dramatic arc bend (curved along vertical axis)
        if bend:
            u = u + bend * 0.55 * (v * v - 0.33)
            # Slight compensating vertical arch so curved shapes stay balanced
            v = v - abs(bend) * 0.08 * (u * u - 0.33)

        # 5. Dynamic shear lean
        if lean:
            u = u - v * lean * 0.62

        # 6. Free-form handle pulls (smooth Gaussian RBF / Puppet-Warp-like drag)
        if handles:
            du_tot, dv_tot = 0.0, 0.0
            for hx, hy, pdx, pdy, rad in handles:
                dist = hypot(u - hx, v - hy)
                # Smooth Wendland/Gaussian falloff: full pull at handle, zero far away
                w_h = exp(-0.5 * (dist / rad) ** 2)
                du_tot += pdx * w_h
                dv_tot += pdy * w_h
            u += du_tot
            v += dv_tot

        out.append((cx + u * hw, cy + v * hh))
    return out
