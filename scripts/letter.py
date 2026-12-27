"""Local, reproducible manga lettering. Python 3.10+, Pillow 10+."""
import argparse
import json
import random
import sys
from functools import lru_cache
from math import cos, hypot, pi, sin
from pathlib import Path
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import balloons as balloons_mod

ROOT = SCRIPT_DIR.parent
ASSETS_DIR = ROOT / "assets"
FONTS = {
    "marker": ASSETS_DIR / "marker/LXGWMarkerGothic-Regular.ttf",
    "impact": ASSETS_DIR / "impact/SmileySans-Oblique.ttf",
    "brush": ASSETS_DIR / "fonts/MaShanZheng-Regular.ttf",
    "cursive": ASSETS_DIR / "fonts/ZhiMangXing-Regular.ttf",
    "cute": ASSETS_DIR / "fonts/ZCOOLKuaiLe-Regular.ttf",
    "thin": ASSETS_DIR / "fonts/LongCang-Regular.ttf",
}
INK = "#162b32"
PAPER = "#fffef6"
OPEN = "“‘（【「《『〈〔"
CLOSE = "！？。，、；：…—”’）》】」』〉〕,.!?;:"
INLINE_HEARTS = {"♡", "♥"}

STYLES = balloons_mod.STYLES
NO_TAIL_STYLES = balloons_mod.NO_TAIL_STYLES
JOINABLE_STYLES = balloons_mod.JOINABLE_STYLES
RESAMPLE = Image.Resampling.LANCZOS


def _rgba(color, alpha=1.0):
    rgb = ImageColor.getrgb(color)
    return (*rgb, max(0, min(255, round(255 * float(alpha)))))


def _default_line(style, item, w, h):
    cfg = balloons_mod.resolve_balloon_cfg(style, item)
    ratio = float(cfg.get("line", 0.009))
    if ratio <= 0:
        return 0
    return max(1, round(min(w, h) * ratio))


def _paper_alpha(style, item):
    cfg = balloons_mod.resolve_balloon_cfg(style, item)
    return float(cfg.get("paper_alpha", 1.0))


def _validate_text(item, allow_empty=False):
    text = item.get("text", "")
    if not text.strip():
        if allow_empty:
            return False
        raise ValueError("请使用 1–320 字对白")
    if len(text) > 320:
        raise ValueError("请使用 1–320 字对白")
    return True


def _parse_box(index, item, W, H, ss):
    x, y, bw, bh = item["box"]
    w, h = round(bw * W * ss), round(bh * H * ss)
    if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < bw <= 1 and 0 < bh <= 1 and min(w, h) >= 12):
        raise ValueError(f"元素 {index} box 无效")
    return round(x * W * ss), round(y * H * ss), w, h


def _parse_tail(style, item, W, H, ss, origin=(0, 0)):
    if "tail" not in item:
        return None
    if style in NO_TAIL_STYLES and "tail_style" not in item:
        raise ValueError(f"{style} 不支持 tail")
    tx, ty = item["tail"]
    if not (0 <= tx <= 1 and 0 <= ty <= 1):
        raise ValueError("tail 超出画布")
    return int(tx * W * ss - origin[0]), int(ty * H * ss - origin[1])


def _resolve_asset(item, base):
    if "asset" in item:
        cand = ASSETS_DIR / item["asset"]
        if cand.is_file():
            return cand
        raise ValueError(f"未找到内置素材: {item['asset']}")
    return base / item["file"]


@lru_cache(maxsize=24)
def font(path, size):
    return ImageFont.truetype(str(path), max(2, int(size)))


def face(item, base, default):
    name = item.get("font", default)
    path = FONTS.get(name, base / name)
    probe = font(path, 48)
    def glyph(c):
        m = probe.getmask(c)
        return m.size, bytes(m)
    missing = glyph("\U0010ffff")
    bad = sorted({c for c in item["text"] if not c.isspace() and c not in INLINE_HEARTS and glyph(c) == missing})
    if bad:
        raise ValueError(f"{path.name} 缺字 {''.join(bad)}，请更换 font")
    return path


def wrap(text, capacity):
    lines = []
    for part in text.split("\n"):
        while len(part) > capacity:
            n = capacity
            while n > 1 and (part[n] in CLOSE or part[n - 1] in OPEN):
                n -= 1
            if part[n] in CLOSE:
                n = capacity
                while n < len(part) and part[n] in CLOSE:
                    n += 1
            lines.append(part[:n])
            part = part[n:]
        if part:
            lines.append(part)
    return lines


def _render_inline_heart(ch, size, ink, halo_color, halo, bold):
    """Render a crisp inline vector heart (♡ hollow or ♥ solid) matching glyph metrics & halo."""
    import symbols as symbols_mod
    dim = max(12, round(size * 1.05))
    pad = max(4, halo + bold + 4)
    tile = Image.new("RGBA", (dim + pad * 2, dim + pad * 2), (0, 0, 0, 0))
    is_hollow = (ch == "♡")
    h_item = {
        "hollow": is_hollow,
        "highlight": 0.0,
        "roundness": 0.56,
        "cleft": 0.55,
        "point": 0.52,
        "sketch": 0.0,
        "stroke": 0.11 if is_hollow else 0.0,
        "outline": halo_color if halo > 0 else None,
        "line": (halo + bold * 0.5) / max(1.0, dim * 0.82) if halo > 0 else 0.0,
    }
    if is_hollow and halo > 0:
        h_item["fill"] = halo_color
    symbols_mod.draw_symbol(tile, "heart", round(dim * 0.80), round(dim * 0.80), ink, halo_color, random.Random(7), h_item)
    bbox = tile.getbbox()
    return tile.crop(bbox) if bbox else tile


def _render_text_run(s, f, size, ink, halo_color, halo, bold):
    """Render a horizontal string run that may mix normal glyphs with inline vector hearts (♡/♥)."""
    if not any(c in INLINE_HEARTS for c in s):
        pad = bold + halo + 4
        l, t, r, b = f.getbbox(s)
        glyph = Image.new("RGBA", (max(1, r - l + 2 * pad), max(1, b - t + 2 * pad)), (0, 0, 0, 0))
        draw = ImageDraw.Draw(glyph)
        if halo > 0:
            draw.text((pad - l, pad - t), s, font=f, fill=halo_color, stroke_fill=halo_color, stroke_width=halo + bold)
        draw.text((pad - l, pad - t), s, font=f, fill=ink, stroke_width=bold)
        return glyph

    # Split into normal text segments and inline heart tokens, then assemble horizontally
    parts = []
    buf = []
    for c in s:
        if c in INLINE_HEARTS:
            if buf:
                parts.append(("text", "".join(buf)))
                buf = []
            parts.append(("heart", c))
        else:
            buf.append(c)
    if buf:
        parts.append(("text", "".join(buf)))

    imgs = []
    for kind, val in parts:
        if kind == "heart":
            imgs.append(_render_inline_heart(val, size, ink, halo_color, halo, bold))
        else:
            imgs.append(_render_text_run(val, f, size, ink, halo_color, halo, bold))
    gap = max(2, round(size * 0.06))
    tw = sum(im.width for im in imgs) + gap * max(0, len(imgs) - 1)
    th = max(im.height for im in imgs)
    out = Image.new("RGBA", (max(1, tw), max(1, th)), (0, 0, 0, 0))
    cur_x = 0
    for im in imgs:
        out.alpha_composite(im, (cur_x, (th - im.height) // 2))
        cur_x += im.width + gap
    return out


def typeset(item, style, w, h, path, ink, paper):
    vertical = item.get("vertical", False)
    text = item["text"]
    factor = {
        "shout": 0.52, "burst": 0.48, "caption": 0.84, "tag": 0.82,
        "radio": 0.80, "aside": 0.93, "thought": 0.66, "dark": 0.60,
        "polygon": 0.74, "oval": 0.74,
    }.get(style, 0.69)
    availw, availh = w * factor, h * factor
    u, v = (availh, availw) if vertical else (availw, availh)
    best = 0
    longest = max(map(len, text.splitlines()))
    for cap in ([longest] if "\n" in text else range(1, longest + 1)):
        lines = wrap(text, cap)
        size = min(u / max(map(len, lines)), v / (1.18 * len(lines) - 0.18))
        if size > best:
            best, rows = size, lines
    size = max(2, int(best * item.get("size", 1)))
    f = font(path, size)
    bold = round(size * item.get("bold", 0.008 if style in ("shout", "burst") else 0.005))

    # Support text halo on ANY style (aside defaults to 0.075; others via `halo` / `text_halo`)
    raw_halo = item.get("text_halo", item.get("halo"))
    if raw_halo is None:
        halo_ratio = 0.075 if style == "aside" else 0.0
    else:
        halo_ratio = float(raw_halo)
    halo = max(0, round(size * halo_ratio))
    halo_color = item.get("halo_color", item.get("text_halo_color", paper))

    slots = []
    for j, row in enumerate(rows):
        offset = (j - (len(rows) - 1) * 0.5) * size * 1.18
        if vertical:
            for i, c in enumerate(row):
                y = (i - (len(row) - 1) * 0.5) * size
                if c in "，。、":
                    slots.append((-offset + size * 0.24, y - size * 0.25, c, False))
                else:
                    slots.append((-offset, y, c, c in "…—～（）《》「」『』"))
        else:
            slots.append((0, offset, row, False))
    canvas = Image.new("RGBA", (int(2 * w + size * 2), int(2 * h + size * 2)))
    for x, y, s, rotate in slots:
        if not s.strip():
            continue
        if len(s) == 1 and s in INLINE_HEARTS:
            glyph = _render_inline_heart(s, size, ink, halo_color, halo, bold)
        else:
            glyph = _render_text_run(s, f, size, ink, halo_color, halo, bold)
        if rotate:
            glyph = glyph.transpose(Image.Transpose.ROTATE_270)
        canvas.alpha_composite(glyph, (round(canvas.width / 2 + x - glyph.width / 2),
                                       round(canvas.height / 2 + y - glyph.height / 2)))
    bbox = canvas.getbbox()
    if not bbox:
        return Image.new("RGBA", (4, 4), (0, 0, 0, 0))
    canvas = canvas.crop(bbox)

    # Optional soft outer drop-glow around text (Fig 3: white-stroked floating text with dark misty glow!)
    text_glow = float(item.get("text_glow", 0.0) or 0.0)
    if text_glow > 0:
        g_rad = max(2.0, size * text_glow)
        g_pad = int(g_rad * 3.0) + 4
        g_col = item.get("text_glow_color", "#141418")
        g_alpha = float(item.get("text_glow_alpha", 0.72))
        padded = Image.new("RGBA", (canvas.width + g_pad * 2, canvas.height + g_pad * 2), (0, 0, 0, 0))
        padded.alpha_composite(canvas, (g_pad, g_pad))
        a_ch = padded.getchannel("A")
        # Dilate slightly before blur so the dark aura wraps cleanly outside the white halo
        g_mask = a_ch.filter(ImageFilter.GaussianBlur(radius=g_rad)).point(lambda v: min(255, round(v * g_alpha * 1.45)))
        glow_layer = Image.new("RGBA", padded.size, (*ImageColor.getrgb(g_col), 0))
        glow_layer.putalpha(g_mask)
        glow_layer.alpha_composite(padded)
        canvas = glow_layer.crop(glow_layer.getbbox())

    canvas.thumbnail((int(availw), int(availh)), RESAMPLE)
    return canvas


def effect(item, path, ink, paper, rng):
    """Unified parametric SFX renderer: supports horizontal/vertical, inline ♡/♥,
    bend/taper/lean warp layout, and crisp SDF multi-layer outline + drop shadow + glow."""
    text = item["text"]
    if "\n" in text:
        raise ValueError("每组拟声词单独放一个元素")
    mode = item.get("effect", "hit")
    if mode not in ("hit", "beat", "rush", "fade", "flat"):
        raise ValueError("unknown effect " + mode)
    vertical = bool(item.get("vertical", False))
    bend = float(item.get("bend", 0.0))
    taper_x = float(item.get("taper_x", 0.0))
    lean = float(item.get("lean", 0.32 if mode == "rush" else 0.0))
    n = len(text)
    if n > 32:
        raise ValueError("拟声词过长，请拆分")

    base_sz = 190
    f = font(path, base_sz)
    bold_px = round(base_sz * float(item.get("bold", 0.009 if mode == "hit" else 0.0)))
    glyphs = []
    pos = skip = 0
    for j, c in enumerate(text):
        if j < skip:
            continue
        t = j / max(n - 1, 1)
        t_c = t - 0.5  # centered [-0.5, 0.5]
        if c == "—" and text[j:j + 2] == "——":
            skip = j + len(text[j:]) - len(text[j:].lstrip("—"))
            span = round(130 * (skip - j))
            cell = Image.new("L", (span, 38), 0)
            ImageDraw.Draw(cell).polygon([(6, 7), (span - 1, 0), (span - 8, 9), (0, 37)], 255)
            if vertical:
                cell = cell.transpose(Image.Transpose.ROTATE_270)
            glyphs.append((pos, 0, cell))
            pos += (cell.height if vertical else cell.width) + 12
            continue

        scale, ang, off_perp = {
            "beat": (1.0 - 0.18 * (j % 2), (-1) ** j * 10, 26 * (j % 2)),
            "hit": (1.0 - 0.30 * t, rng.uniform(-9, 9), -20 * sin(t * pi)),
            "rush": (0.74 + 0.26 * t, -8, 16 * sin(t * pi)),
            "fade": (1.0 - 0.46 * t, 8 * sin(t * pi), 32 * t),
            "flat": (1.0, 0.0, 0.0),
        }[mode]
        # Apply parametric perspective taper & dramatic arc bend along glyph sequence
        scale *= max(0.35, 1.0 + taper_x * 0.75 * t_c)
        off_perp += bend * 140.0 * (t_c * t_c - 0.08)
        ang += bend * 38.0 * (-t_c)

        if c in INLINE_HEARTS:
            h_im = _render_inline_heart(c, base_sz, "#ffffff", "#ffffff", 0, bold_px)
            cell = h_im.getchannel("A")
        else:
            cell = Image.new("L", (320, 320), 0)
            l, a, r, b = f.getbbox(c)
            ImageDraw.Draw(cell).text(
                (160 - (l + r) / 2, 160 - (a + b) / 2), c, font=f, fill=255, stroke_width=bold_px,
            )
            if abs(lean) > 0.01:
                cell = cell.transform(cell.size, Image.Transform.AFFINE, (1, lean, -160 * lean, 0, 1, 0), Image.Resampling.BICUBIC)
            cell = cell.rotate(ang, Image.Resampling.BICUBIC)
        if not cell.getbbox():
            pos += 56
            continue
        cell = cell.crop(cell.getbbox())
        ratio = scale * 184 / max(max(cell.size), 165)
        cell = cell.resize((max(1, round(cell.width * ratio)), max(1, round(cell.height * ratio))), RESAMPLE)
        glyphs.append((pos, round(off_perp), cell))
        pos += (cell.height if vertical else cell.width) + round(scale * 12)

    pad = 96
    if vertical:
        cw = max((g[2].width for g in glyphs), default=180) + pad * 2 + 160
        ch = pos + pad * 2 + 80
        mask = Image.new("L", (cw, ch), 0)
        cx_m = cw // 2
        for p_along, p_perp, g in glyphs:
            mask.paste(g, (cx_m + p_perp - g.width // 2, pad + p_along), g)
    else:
        cw = pos + pad * 2 + 80
        ch = max((g[2].height for g in glyphs), default=180) + pad * 2 + 160
        mask = Image.new("L", (cw, ch), 0)
        cy_m = ch // 2
        for p_along, p_perp, g in glyphs:
            mask.paste(g, (pad + p_along, cy_m + p_perp - g.height // 2), g)

    # Crisp SDF multi-layer composite: glow -> shadow -> outer_ink -> paper halo -> ink fill
    out = Image.new("RGBA", mask.size, (0, 0, 0, 0))
    halo_r = float(item.get("halo", 14.0))
    paper_m = balloons_mod._sdf_dilate_mask(mask, halo_r) if paper and halo_r > 0 else mask

    text_glow = float(item.get("text_glow", 0.0) or 0.0)
    if text_glow > 0:
        g_col = item.get("text_glow_color", "#141418")
        g_rad = max(3.0, base_sz * text_glow)
        g_m = paper_m.filter(ImageFilter.GaussianBlur(radius=g_rad)).point(lambda v: min(255, round(v * 1.15)))
        g_img = Image.new("RGBA", mask.size, (*ImageColor.getrgb(g_col), 0))
        g_img.putalpha(g_m)
        out.alpha_composite(g_img)

    shadow_col = item.get("shadow", INK)
    if shadow_col:
        sh_m = balloons_mod._sdf_dilate_mask(paper_m, 2.0)
        sh_img = Image.new("RGBA", mask.size, (*ImageColor.getrgb(shadow_col), 0))
        sh_img.putalpha(sh_m)
        out.alpha_composite(sh_img, (8, 12))

    outer_ink = item.get("outer_ink")
    if outer_ink:
        oi_m = balloons_mod._sdf_dilate_mask(paper_m, max(3.0, float(item.get("outer_ink_width", 5.0))))
        oi_img = Image.new("RGBA", mask.size, (*ImageColor.getrgb(outer_ink), 0))
        oi_img.putalpha(oi_m)
        out.alpha_composite(oi_img)

    if paper and halo_r > 0:
        p_img = Image.new("RGBA", mask.size, (*ImageColor.getrgb(paper), 0))
        p_img.putalpha(paper_m)
        out.alpha_composite(p_img)

    ink_img = Image.new("RGBA", mask.size, (*ImageColor.getrgb(ink), 0))
    ink_img.putalpha(mask)
    out.alpha_composite(ink_img)
    return out.crop(out.getbbox())


def center_on(layer, stamp, x, y, angle=0):
    if angle:
        stamp = stamp.rotate(angle, Image.Resampling.BICUBIC, expand=True)
    layer.alpha_composite(stamp, (round(x - stamp.width / 2), round(y - stamp.height / 2)))


def decorate(layer, style, w, h, ink, paper, rng, item=None):
    """Pure vector parametric manga symbols (delegates to scripts/symbols.py)."""
    import symbols as symbols_mod
    symbols_mod.draw_symbol(layer, style, w, h, ink, paper, rng, item)


def _render_join_group(members, plan, base, W, H, ss):
    size_ss = (W * ss, H * ss)
    tile = Image.new("RGBA", size_ss)
    d = ImageDraw.Draw(tile)
    geoms = []
    for mi, mit in members:
        style = mit.get("style", "speech")
        if style not in JOINABLE_STYLES:
            raise ValueError(f"join 暂不支持 {style}")
        has_text = _validate_text(mit, allow_empty=True)
        mx, my, mw, mh = _parse_box(mi, mit, W, H, ss)
        mtip = _parse_tail(style, mit, W, H, ss)
        ink = mit.get("ink", plan.get("ink", INK))
        paper = mit.get("paper", plan.get("paper", PAPER))
        cfg = balloons_mod.resolve_balloon_cfg(style, mit)
        alpha = float(cfg.get("paper_alpha", 1.0))
        line = _default_line(style, mit, mw, mh)
        mrng = random.Random(mit.get("seed", plan.get("seed", 37) + mi))
        pts = balloons_mod.balloon_pts(style, mw, mh, (mx, my), mtip, mrng, mit)
        path = face(mit, base, "impact" if style in ("shout", "burst") else "marker") if has_text else None
        geoms.append((mit, style, cfg, mw, mh, mx, my, mtip, ink, paper, alpha, line, pts, path))

    mask = Image.new("L", size_ss, 0)
    md = ImageDraw.Draw(mask)
    stroke_geoms = []
    for g in geoms:
        md.polygon(g[12], fill=255)
        stroke_geoms.append((g[12], (g[5], g[6]), g[3], g[4]))

    lead_cfg = geoms[0][2]
    lead_ink = geoms[0][8]
    lead_paper = geoms[0][9]
    lead_alpha = geoms[0][10]
    lead_line = geoms[0][11]
    lead_min = min(geoms[0][3], geoms[0][4])
    lead_rng = random.Random(geoms[0][0].get("seed", plan.get("seed", 37)))

    # Reuse the exact same unified skin compositor as single balloons (supports double_gap,
    # outer_halo, outer_ink, glow, rays_ring, line_gaps, soft_edge on joined groups too!)
    balloons_mod.render_skin_from_mask(
        tile, mask, stroke_geoms, lead_cfg, lead_min, lead_ink, lead_paper, lead_alpha, lead_line, lead_rng,
    )

    for mit, style, cfg, mw, mh, mx, my, mtip, ink, paper, alpha, line, pts, path in geoms:
        if mtip and cfg.get("tail_style") == "thought":
            fill_col = ink if cfg.get("invert_fill") else paper
            stroke_col = paper if cfg.get("invert_fill") else ink
            balloons_mod._thought_dots(d, mw, mh, (mx, my), mtip, _rgba(fill_col, alpha), stroke_col, max(1, line))
        if path is not None:
            default_tc = paper if cfg.get("invert_fill") else ink
            stamp = typeset(mit, style, mw, mh, path, mit.get("color", default_tc), paper)
            center_on(tile, stamp, mx, my, mit.get("text_angle", 0))

    if ss > 1:
        tile = tile.resize((W, H), RESAMPLE)
    return tile, (0, 0)


def _render_single(index, item, plan, base, W, H, ss):
    rng = random.Random(item.get("seed", plan.get("seed", 37) + index))
    style = item.get("style", "speech")
    X, Y, w, h = _parse_box(index, item, W, H, ss)
    tip = _parse_tail(style, item, W, H, ss, origin=(X, Y))
    angle = item.get("angle", 0)
    if angle and tip:
        raise ValueError("带尾巴的气泡请使用 text_angle")
    has_outer = bool(
        item.get("outer_halo") or item.get("outer_ink") or item.get("glow")
        or item.get("text_glow") or item.get("pull") or item.get("double_gap")
        or item.get("rays_ring") or item.get("soft_edge")
    )
    pad_k = 1.25 if (item.get("edge") or style in ("burst", "flash", "melt") or has_outer) else (
        0.98 if style in ("mist", "dark", "shout", "jagged_box") else (0.78 if style in ("double", "narration") else 0.66)
    )
    px, py = int(pad_k * w), int(pad_k * h)
    if angle:
        px = py = int(max(0.68, pad_k) * hypot(w, h))
    if tip:
        px = max(px, abs(tip[0])) + int(0.14 * abs(tip[1])) + round(0.15 * min(w, h)) + 8
        py = max(py, abs(tip[1])) + int(0.14 * abs(tip[0])) + round(0.15 * min(w, h)) + 8
        tip = (px + tip[0], py + tip[1])
    tile = Image.new("RGBA", (2 * px, 2 * py))
    ink = item.get("ink", plan.get("ink", INK))
    paper = item.get("paper", plan.get("paper", PAPER))
    path = None
    if style in STYLES:
        has_text = _validate_text(item, allow_empty=(style != "aside"))
        if has_text:
            path = face(item, base, "impact" if style in ("shout", "burst") else "marker")
    elif style == "sfx":
        _validate_text(item)
        path = face(item, base, "impact")

    if style in STYLES:
        cfg = balloons_mod.resolve_balloon_cfg(style, item)
        line = _default_line(style, item, w, h)
        balloons_mod.draw_balloon(tile, style, w, h, (px, py), tip, ink, paper, line, rng, _paper_alpha(style, item), item)
        if path is not None:
            default_tc = paper if cfg.get("invert_fill") else ink
            text_color = item.get("color", default_tc)
            stamp = typeset(item, style, w, h, path, text_color, paper)
            edge = item.get("edge")
            tx_off = {"left": -w * 0.08, "right": w * 0.08}.get(edge, 0)
            ty_off = {"top": -h * 0.08, "bottom": h * 0.08}.get(edge, 0)
            center_on(tile, stamp, px + tx_off, py + ty_off, item.get("text_angle", 0))
    elif style in ("sfx", "asset"):
        if style == "asset":
            with Image.open(_resolve_asset(item, base)) as img:
                stamp = img.convert("RGBA")
            if item.get("tint"):
                alpha = stamp.getchannel("A")
                stamp = Image.new("RGBA", stamp.size, item["tint"])
                stamp.putalpha(alpha)
        else:
            stamp = effect(item, path, ink, paper, rng)
        stamp = stamp.resize((w, h), RESAMPLE) if item.get("stretch") else ImageOps.contain(stamp, (w, h), RESAMPLE)
        center_on(tile, stamp, px, py)
    else:
        decorate(tile, style, w, h, ink, paper, rng, item)
    if angle:
        tile = tile.rotate(angle, Image.Resampling.BICUBIC)
    if ss > 1:
        tile = tile.resize((round(2 * px / ss), round(2 * py / ss)), RESAMPLE)
    return tile, (round((X - px) / ss), round((Y - py) / ss))


def _render_decal_text(item, path, ink, stroke_color):
    """Render crisp decal text preserving explicit line breaks (no forced mid-word wrapping)."""
    text = item["text"]
    vertical = bool(item.get("vertical", False))
    lines = [ln for ln in text.split("\n")]
    size = 160
    f = font(path, size)
    bold = max(0, round(size * float(item.get("bold", 0.0))))
    halo = max(0, round(size * float(item.get("halo", 0.0))))
    pad = bold + halo + 8

    slots = []
    max_len = max((len(ln) for ln in lines), default=1)
    est_w = round((len(lines) * 1.35 if vertical else max_len * 1.25) * size) + pad * 4 + 256
    est_h = round((max_len * 1.25 if vertical else len(lines) * 1.35) * size) + pad * 4 + 256
    canvas = Image.new("RGBA", (max(256, est_w), max(256, est_h)), (0, 0, 0, 0))

    for j, row in enumerate(lines):
        offset = (j - (len(lines) - 1) * 0.5) * size * 1.18
        if vertical:
            for i, c in enumerate(row):
                y = (i - (len(row) - 1) * 0.5) * size
                if c in "，。、":
                    slots.append((-offset + size * 0.24, y - size * 0.25, c, False))
                else:
                    slots.append((-offset, y, c, c in "…—～（）《》「」『』"))
        else:
            slots.append((0, offset, row, False))

    for x, y, s, rotate in slots:
        if not s.strip():
            continue
        if len(s) == 1 and s in INLINE_HEARTS:
            glyph = _render_inline_heart(s, size, ink, stroke_color, halo, bold)
        else:
            glyph = _render_text_run(s, f, size, ink, stroke_color, halo, bold)
        if rotate:
            glyph = glyph.transpose(Image.Transpose.ROTATE_270)
        canvas.alpha_composite(
            glyph,
            (round(canvas.width / 2 + x - glyph.width / 2), round(canvas.height / 2 + y - glyph.height / 2)),
        )
    bbox = canvas.getbbox()
    if not bbox:
        raise ValueError("decal 文字渲染为空")
    return canvas.crop(bbox)


def _make_decal_stamp(item, plan, base, rng):
    """Build a crisp high-res RGBA stamp (with transparent pad) from text, built-in vector symbol, or PNG."""
    ink = item.get("color", item.get("ink", plan.get("ink", INK)))
    paper = item.get("paper", plan.get("paper", PAPER))
    if "file" in item or "asset" in item:
        with Image.open(_resolve_asset(item, base)) as img:
            stamp = img.convert("RGBA")
        if item.get("tint"):
            alpha = stamp.getchannel("A")
            stamp = Image.new("RGBA", stamp.size, item["tint"])
            stamp.putalpha(alpha)
    elif "symbol" in item:
        sym = item["symbol"]
        tile = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        sym_item = dict(item)
        sym_item.setdefault("outline", None)
        decorate(tile, sym, 360, 360, ink, paper, rng, sym_item)
        bbox = tile.getbbox()
        if not bbox:
            raise ValueError(f"decal symbol {sym} 渲染为空")
        stamp = tile.crop(bbox)
    else:
        _validate_text(item)
        path = face(item, base, "brush")
        stroke_color = item.get("stroke", paper)
        stamp = _render_decal_text(item, path, ink, stroke_color)

    pad = max(16, round(max(stamp.width, stamp.height) * 0.06))
    padded = Image.new("RGBA", (stamp.width + pad * 2, stamp.height + pad * 2), (0, 0, 0, 0))
    padded.alpha_composite(stamp, (pad, pad))
    return padded


def _render_decal(index, item, plan, base, source_rgb_u8, W, H, decal_mode_override=None):
    """Project a decal (text / vector symbol / PNG) onto source surface via scripts/decal.py."""
    try:
        import numpy as np
        import decal as decal_mod
    except ImportError as exc:
        raise RuntimeError(
            f"style='decal' 需要 opencv-python、numpy 与 onnxruntime 依赖（缺失: {exc.name}）。"
            f"请使用 uv run --with Pillow --with opencv-python-headless --with numpy --with onnxruntime 运行。"
        ) from exc

    x, y, bw, bh = item["box"]
    if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < bw <= 1 and 0 < bh <= 1):
        raise ValueError(f"元素 {index} box 无效")

    rng = random.Random(item.get("seed", plan.get("seed", 37) + index))
    stamp = _make_decal_stamp(item, plan, base, rng)
    cfg = decal_mod.resolve_params(item)
    mode = decal_mode_override or item.get("mode", plan.get("decal_mode", "depth"))
    layer_rgba, _ = decal_mod.render_decal_layer(
        source_rgb_u8,
        np.array(stamp, dtype=np.uint8),
        item["box"],
        mode=mode,
        angle=float(item.get("angle", 0.0)),
        stretch=bool(item.get("stretch", False)),
        seed=item.get("seed", plan.get("seed", 37) + index),
        **cfg,
    )
    pil_layer = Image.fromarray(layer_rgba, "RGBA")
    bbox = pil_layer.getbbox()
    if not bbox:
        return pil_layer, (0, 0)
    return pil_layer.crop(bbox), (bbox[0], bbox[1])


def _planned_layers(plan):
    """Return ordered list of (index, label, split_filename, members_or_item)."""
    layers, done_joins = [], set()
    items = plan["items"]
    for index, item in enumerate(items, 1):
        join_id = item.get("join")
        if join_id is not None:
            if join_id in done_joins:
                continue
            done_joins.add(join_id)
            members = [(i, it) for i, it in enumerate(items, 1) if it.get("join") == join_id]
            layers.append((index, f"join:{join_id}", f"{index:02}-join_{join_id}.png", members))
        else:
            style = item.get("style", "speech")
            layers.append((index, style, f"{index:02}-{style}.png", item))
    return layers


def render(plan, base, source, out_path, overlay_path=None, split_dir=None, save_layout_path=None, decal_mode=None):
    ss = plan.get("scale", 2)
    if ss not in (1, 2, 3, 4):
        raise ValueError("scale 范围 1–4")
    if not plan.get("items"):
        raise ValueError("items 不能为空")
    W, H = source.size
    overlay = Image.new("RGBA", source.size)
    report = []
    if split_dir is not None:
        split_dir.mkdir(parents=True, exist_ok=True)
    source_rgb_u8 = None
    if any(it.get("style") == "decal" for it in plan["items"]):
        import numpy as np
        source_rgb_u8 = np.array(source.convert("RGB"), dtype=np.uint8)
    for index, label, split_name, payload in _planned_layers(plan):
        if isinstance(payload, list):
            tile, offset = _render_join_group(payload, plan, base, W, H, ss)
        elif payload.get("style") == "decal":
            tile, offset = _render_decal(index, payload, plan, base, source_rgb_u8, W, H, decal_mode_override=decal_mode)
        else:
            tile, offset = _render_single(index, payload, plan, base, W, H, ss)
        bounds = tile.getbbox()
        if not bounds:
            raise ValueError(f"元素 {index} 为空")
        rect = [b + offset[i % 2] for i, b in enumerate(bounds)]
        edge = payload.get("edge") if not isinstance(payload, list) else None
        tol = 4 if label == "focus" else 0
        clipped = (
            (rect[0] < -tol and edge != "left") or
            (rect[1] < -tol and edge != "top") or
            (rect[2] > W + tol and edge != "right") or
            (rect[3] > H + tol and edge != "bottom")
        )
        report.append(dict(item=index, style=label, bounds=rect, clipped=clipped))
        if clipped:
            print(f"警告：元素 {index} 超出画布", file=sys.stderr)
        overlay.alpha_composite(tile, offset)
        if split_dir is not None:
            single = Image.new("RGBA", source.size)
            single.alpha_composite(tile, offset)
            single.save(split_dir / split_name)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    composed = Image.alpha_composite(source, overlay)
    ext = out_path.suffix.lower()
    if ext in (".jpg", ".jpeg"):
        composed.convert("RGB").save(out_path, format="JPEG", quality=95, subsampling=0)
    elif ext == ".webp":
        composed.save(out_path, format="WEBP", lossless=True)
    else:
        composed.save(out_path, format="PNG")

    if overlay_path is not None:
        overlay_path.parent.mkdir(parents=True, exist_ok=True)
        overlay.save(overlay_path, format="PNG")

    if save_layout_path is not None:
        save_layout_path.parent.mkdir(parents=True, exist_ok=True)
        save_layout_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("image", type=Path, help="source image path")
    p.add_argument("layout", type=Path, help="layout JSON path")
    p.add_argument("out", type=Path, help="output image path (e.g. out.png) or output directory")
    p.add_argument("--overlay", nargs="?", const="AUTO", help="optional transparent full-canvas overlay PNG path")
    p.add_argument("--split", nargs="?", const="AUTO", help="optional directory to save per-element transparent PNGs")
    p.add_argument("--no-layout", action="store_true", help="do not save a companion reproducible .layout.json beside output")
    p.add_argument("--decal-mode", choices=("depth", "algo", "flat"), default=None, help="override surface decal projection mode")
    args = p.parse_args()

    plan = json.loads(args.layout.read_text(encoding="utf-8-sig"))
    with Image.open(args.image) as img:
        source = ImageOps.exif_transpose(img).convert("RGBA")

    img_exts = {".png", ".jpg", ".jpeg", ".webp"}
    is_file_target = args.out.suffix.lower() in img_exts
    if is_file_target:
        out_path = args.out
        overlay_path = None if args.overlay is None else (
            out_path.with_name(f"{out_path.stem}.overlay.png") if args.overlay == "AUTO" else Path(args.overlay)
        )
        split_dir = None if args.split is None else (
            out_path.with_name(f"{out_path.stem}_layers") if args.split == "AUTO" else Path(args.split)
        )
        save_layout_path = None if args.no_layout else out_path.with_name(f"{out_path.stem}.layout.json")
    else:
        out_dir = args.out
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / "result.png"
        overlay_path = None if args.overlay is None else (
            out_dir / "overlay.png" if args.overlay == "AUTO" else Path(args.overlay)
        )
        split_dir = None if args.split is None else (
            out_dir if args.split == "AUTO" else Path(args.split)
        )
        save_layout_path = None if args.no_layout else out_dir / "layout.json"

    inputs = {args.image.resolve()}
    inputs.update((args.layout.parent / it["file"]).resolve() for it in plan["items"] if "file" in it)
    if out_path.resolve() in inputs:
        p.error("输出图片路径与输入原图重复，请指定不同的输出路径")
    if save_layout_path is not None and save_layout_path.resolve() == args.layout.resolve():
        save_layout_path = None

    render(plan, args.layout.parent, source, out_path, overlay_path, split_dir, save_layout_path, decal_mode=args.decal_mode)


if __name__ == "__main__":
    main()
