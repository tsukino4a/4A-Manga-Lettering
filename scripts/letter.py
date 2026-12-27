"""Local, reproducible manga lettering. Python 3.10+, Pillow 10+."""
import argparse
import json
import random
import sys
from functools import lru_cache
from math import atan2, cos, hypot, pi, sin
from pathlib import Path
from PIL import Image, ImageColor, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[1]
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
STYLES = {
    "speech", "thought", "shout", "tremble", "whisper",
    "caption", "aside", "flash", "dark", "mist", "radio", "double", "tag",
}
NO_TAIL_STYLES = {"caption", "aside", "flash", "mist", "tag"}
JOINABLE_STYLES = STYLES - {"aside", "flash", "mist", "dark", "double"}
DEFAULT_LINE = {"shout": 0.015, "whisper": 0.006, "caption": 0.0045, "tag": 0.0055, "radio": 0.007, "double": 0.0065}
DEFAULT_ALPHA = {"caption": 0.86, "flash": 0.96, "mist": 0.92, "tag": 0.92, "dark": 0.96}
RESAMPLE = Image.Resampling.LANCZOS


def _rgba(color, alpha=1.0):
    rgb = ImageColor.getrgb(color)
    return (*rgb, max(0, min(255, round(255 * float(alpha)))))


def _default_line(style, item, w, h):
    ratio = item.get("line", DEFAULT_LINE.get(style, 0.009))
    return max(1, round(min(w, h) * ratio))


def _paper_alpha(style, item):
    val = item.get("paper_alpha")
    return DEFAULT_ALPHA.get(style, 1.0) if val is None else float(val)


def _validate_text(item):
    text = item.get("text", "")
    if not text.strip() or len(text) > 320:
        raise ValueError("请使用 1–320 字对白")


def _parse_box(index, item, W, H, ss):
    x, y, bw, bh = item["box"]
    w, h = round(bw * W * ss), round(bh * H * ss)
    if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < bw <= 1 and 0 < bh <= 1 and min(w, h) >= 12):
        raise ValueError(f"元素 {index} box 无效")
    return round(x * W * ss), round(y * H * ss), w, h


def _parse_tail(style, item, W, H, ss, origin=(0, 0)):
    if "tail" not in item:
        return None
    if style in NO_TAIL_STYLES:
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
    bad = sorted({c for c in item["text"] if not c.isspace() and glyph(c) == missing})
    if bad:
        raise ValueError(f"{path.name} 缺字 {''.join(bad)}，请更换 font")
    return path


def stroke(draw, points, ink, width, dotted=False):
    for k, (a, b) in enumerate(zip(points, points[1:])):
        if dotted and k % 10 >= 6:
            continue
        scale = 1 + 0.22 * sin(k * 0.114) + 0.09 * cos(k * 0.241)
        draw.line([a, b], fill=ink, width=max(1, round(width * scale)))


def _rounded_rect_pts(cx, cy, w, h, r, tip=None):
    """Polygon points for a rounded rectangle, optionally with a zigzag radio tail."""
    r = min(r, w * 0.42, h * 0.42)
    corners = [
        (cx + w / 2 - r, cy - h / 2 + r, -pi / 2, 0),
        (cx + w / 2 - r, cy + h / 2 - r, 0, pi / 2),
        (cx - w / 2 + r, cy + h / 2 - r, pi / 2, pi),
        (cx - w / 2 + r, cy - h / 2 + r, pi, 3 * pi / 2),
    ]
    pts = []
    for ox, oy, a0, a1 in corners:
        for k in range(13):
            a = a0 + (a1 - a0) * k / 12
            pts.append((ox + r * cos(a), oy + r * sin(a)))
    if not tip:
        pts.append(pts[0])
        return pts
    # Insert a clean non-self-intersecting zigzag lightning tail at the closest perimeter point to tip
    best_i = min(range(len(pts)), key=lambda i: hypot(pts[i][0] - tip[0], pts[i][1] - tip[1]))
    n = len(pts)
    gap = 2
    p_start = pts[(best_i - gap) % n]
    p_end = pts[(best_i + gap) % n]
    mid_x, mid_y = (p_start[0] + p_end[0]) / 2, (p_start[1] + p_end[1]) / 2
    vx, vy = tip[0] - mid_x, tip[1] - mid_y
    vlen = max(1.0, hypot(vx, vy))
    # Ensure normal (nx, ny) points from p_end side toward p_start side
    nx, ny = -vy / vlen, vx / vlen
    if (p_start[0] - mid_x) * nx + (p_start[1] - mid_y) * ny < 0:
        nx, ny = -nx, -ny
    zig = min(w, h) * 0.13
    bw = min(w, h) * 0.042
    # Center spine of the Z-kink: mid -> k1 (shifted +n) -> k2 (shifted -n) -> tip
    k1x, k1y = mid_x + vx * 0.48 + nx * zig, mid_y + vy * 0.48 + ny * zig
    k2x, k2y = mid_x + vx * 0.46 - nx * zig * 0.55, mid_y + vy * 0.46 - ny * zig * 0.55
    # Outer (+n) edge: p_start -> k1_out -> k2_out -> tip; Inner (-n) edge: tip -> k2_in -> k1_in -> p_end
    k1_out = (k1x + nx * bw * 0.9, k1y + ny * bw * 0.9)
    k2_out = (k2x + nx * bw * 1.1 + vx * 0.05, k2y + ny * bw * 1.1 + vy * 0.05)
    k2_in = (k2x - nx * bw * 0.7, k2y - ny * bw * 0.7)
    k1_in = (k1x - nx * bw * 1.1 - vx * 0.05, k1y - ny * bw * 1.1 - vy * 0.05)
    ordered = [pts[(best_i + gap + k) % n] for k in range(n - 2 * gap + 1)]
    tail_pts = [k1_out, k2_out, tip, k2_in, k1_in]
    return ordered + tail_pts + [ordered[0]]


def _balloon_pts(style, w, h, center, tip, rng):
    cx, cy = center
    if style == "caption":
        return [
            (cx - w / 2, cy - h / 2), (cx + w / 2, cy - h / 2),
            (cx + w / 2, cy + h / 2), (cx - w / 2, cy + h / 2),
            (cx - w / 2, cy - h / 2),
        ]
    if style in ("tag", "radio"):
        return _rounded_rect_pts(cx, cy, w, h, min(w, h) * (0.20 if style == "tag" else 0.16), tip if style == "radio" else None)
    phase = rng.random() * pi * 2
    n = 480
    def point(a, r):
        return cx + w / 2 * r * cos(a), cy + h / 2 * r * sin(a)
    if tip:
        dx, dy = tip[0] - cx, tip[1] - cy
        angle = atan2(dy / h, dx / w)
        if hypot(2 * dx / w, 2 * dy / h) < 1.035:
            raise ValueError("tail 必须落在气泡轮廓外")
    else:
        angle = phase
    tail = tip and style != "thought"
    gap = 0.123 if tail else 0
    pts = []
    if style == "shout":
        n = rng.randint(19, 25) * 2
    elif style == "dark":
        n = 180
    for k in range(n + 1):
        a = angle + gap + (2 * pi - 2 * gap) * k / n
        r = 0.966 + 0.018 * sin(3 * a + phase) + 0.013 * cos(5 * a) + 0.003 * sin(13 * a + phase)
        if style == "thought":
            r = 0.995 - 0.108 * abs(sin(7 * a + phase)) ** 3 + 0.02 * cos(4 * a)
        elif style == "tremble":
            r += 0.031 * sin(24 * a + phase) + 0.012 * cos(41 * a)
        elif style == "shout":
            r = rng.uniform(0.70, 0.78) if k % 2 == 0 else rng.uniform(0.88, 1.08)
            if 0 < k < n:
                a += rng.uniform(-0.041, 0.041)
        elif style == "dark":
            r = 0.93 + 0.05 * sin(5 * a + phase) + (rng.uniform(0.06, 0.15) if k % 2 == 0 else rng.uniform(-0.04, 0.02))
        pts.append(point(a, r))
    if tail:
        def curve(p, q, bow):
            x, y = q[0] - p[0], q[1] - p[1]
            return [(p[0] + t * x - bow * y * t * (1 - t), p[1] + t * y + bow * x * t * (1 - t))
                    for t in (i / 32 for i in range(1, 33))]
        pts += curve(pts[-1], tip, 0.31) + curve(tip, pts[0], -0.19)
    else:
        pts[-1] = pts[0]
    return pts


def _soft_ellipse(size, box, color, alpha_f, blur_r):
    """Draw a Gaussian-feathered ellipse by blurring alpha only (no dark RGB halo)."""
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=max(0, min(255, round(255 * alpha_f))))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(1.0, blur_r)))
    img = Image.new("RGBA", size, (*ImageColor.getrgb(color), 0))
    img.putalpha(mask)
    return img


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
    """Soft radial white glow + arc-length-uniform rays."""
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


def _edge_balloon(layer, style, w, h, center, ink, paper, width, rng, alpha, edge):
    """Draw a manga edge-cut half-balloon anchored flush against left/right/top/bottom canvas border."""
    cx, cy = center
    d = ImageDraw.Draw(layer)
    fill_paper = _rgba(paper, alpha)
    # Build full balloon shifted slightly toward the anchored edge so the inner wave/spikes protrude cleanly
    shift = {"left": (-w * 0.35, 0), "right": (w * 0.35, 0), "top": (0, -h * 0.35), "bottom": (0, h * 0.35)}[edge]
    bw = w * (1.75 if edge in ("left", "right") else 1.0)
    bh = h * (1.75 if edge in ("top", "bottom") else 1.0)
    pts = _balloon_pts(style, bw, bh, (cx + shift[0], cy + shift[1]), None, rng)
    raw = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    rd = ImageDraw.Draw(raw)
    rd.polygon(pts, fill=fill_paper)
    if style in ("shout", "tag", "radio"):
        rd.line(pts, ink, width, joint="curve")
    else:
        stroke(rd, pts, ink, width, style == "whisper")
    # Crop flush at the anchored edge of the box (leaving inner side jagged/wavy/curved)
    clip = Image.new("L", layer.size, 0)
    cd = ImageDraw.Draw(clip)
    l = 0 if edge != "left" else round(cx - w / 2)
    r = layer.width if edge != "right" else round(cx + w / 2)
    t = 0 if edge != "top" else round(cy - h / 2)
    b = layer.height if edge != "bottom" else round(cy + h / 2)
    cd.rectangle([l, t, r, b], fill=255)
    a_ch = raw.getchannel("A")
    raw.putalpha(Image.composite(a_ch, Image.new("L", layer.size, 0), clip))
    layer.alpha_composite(raw)


def balloon(layer, style, w, h, center, tip, ink, paper, width, rng, alpha, item):
    if style == "aside":
        return
    edge = (item or {}).get("edge")
    if edge in ("left", "right", "top", "bottom") and style not in ("flash", "mist", "caption", "dark"):
        _edge_balloon(layer, style, w, h, center, ink, paper, width, rng, alpha, edge)
        return
    cx, cy = center
    if style == "flash":
        _flash_balloon(layer, w, h, center, ink, paper, alpha, rng, item)
        return
    if style == "mist":
        pad = min(w, h) * 0.10
        layer.alpha_composite(_soft_ellipse(
            layer.size, [cx - w / 2 - pad, cy - h / 2 - pad, cx + w / 2 + pad, cy + h / 2 + pad],
            paper, alpha, max(3.0, min(w, h) * 0.16),
        ))
        return
    d = ImageDraw.Draw(layer)
    if style == "dark":
        # Gloomy dark halo + jagged dark body (white text inside)
        pad = min(w, h) * 0.08
        layer.alpha_composite(_soft_ellipse(
            layer.size, [cx - w / 2 - pad, cy - h / 2 - pad, cx + w / 2 + pad, cy + h / 2 + pad],
            ink, min(0.55, alpha * 0.6), max(3.0, min(w, h) * 0.11),
        ))
        pts = _balloon_pts("dark", w, h, center, tip, rng)
        d = ImageDraw.Draw(layer)
        d.polygon(pts, fill=_rgba(ink, alpha))
        return
    fill_paper = _rgba(paper, alpha)
    if style == "caption":
        d.rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], fill=fill_paper, outline=ink, width=max(1, width))
        return
    if style == "double":
        # Outer thin ring + inner main balloon
        gap = max(width * 2.4, min(w, h) * 0.032)
        outer_pts = _balloon_pts("speech", w + gap * 2, h + gap * 2, center, None, random.Random(rng.randint(1, 99999)))
        inner_pts = _balloon_pts("speech", w, h, center, tip, rng)
        d.polygon(outer_pts, fill=fill_paper)
        stroke(d, outer_pts, ink, max(1, round(width * 0.8)), False)
        d.polygon(inner_pts, fill=fill_paper)
        stroke(d, inner_pts, ink, width, False)
        return
    pts = _balloon_pts(style, w, h, center, tip, rng)
    d.polygon(pts, fill=fill_paper)
    if style in ("shout", "tag", "radio"):
        d.line(pts, ink, width, joint="curve")
    else:
        stroke(d, pts, ink, width, style == "whisper")
    if tip and style == "thought":
        _thought_dots(d, w, h, center, tip, fill_paper, ink, width)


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


def typeset(item, style, w, h, path, ink, paper):
    vertical = item.get("vertical", False)
    text = item["text"]
    factor = {"shout": 0.52, "caption": 0.84, "tag": 0.82, "radio": 0.80, "aside": 0.93, "thought": 0.66, "dark": 0.64}.get(style, 0.69)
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
    bold = round(size * item.get("bold", 0.008 if style == "shout" else 0.005))
    halo = round(size * float(item.get("halo", 0.075))) if style == "aside" else 0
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
    canvas = Image.new("RGBA", (int(2 * w + size), int(2 * h + size)))
    for x, y, s, rotate in slots:
        if not s.strip():
            continue
        pad = bold + halo + 4
        l, t, r, b = f.getbbox(s)
        glyph = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad))
        draw = ImageDraw.Draw(glyph)
        if halo:
            draw.text((pad - l, pad - t), s, font=f, fill=paper, stroke_fill=paper, stroke_width=halo + bold)
        draw.text((pad - l, pad - t), s, font=f, fill=ink, stroke_width=bold)
        if rotate:
            glyph = glyph.transpose(Image.Transpose.ROTATE_270)
        canvas.alpha_composite(glyph, (round(canvas.width / 2 + x - glyph.width / 2),
                                       round(canvas.height / 2 + y - glyph.height / 2)))
    canvas = canvas.crop(canvas.getbbox())
    canvas.thumbnail((int(availw), int(availh)), RESAMPLE)
    return canvas


def effect(item, path, ink, paper, rng):
    text = item["text"]
    if "\n" in text:
        raise ValueError("每组拟声词单独放一个元素")
    mode = item.get("effect", "hit")
    if mode not in ("hit", "beat", "rush", "fade"):
        raise ValueError("unknown effect " + mode)
    n = len(text)
    if n > 32:
        raise ValueError("拟声词过长，请拆分")
    f = font(path, 190)
    placements = []
    pos = skip = 0
    for j, c in enumerate(text):
        if j < skip:
            continue
        if c == "—" and text[j:j + 2] == "——":
            skip = j + len(text[j:]) - len(text[j:].lstrip("—"))
            width = round(133 * (skip - j))
            cell = Image.new("L", (width, 38))
            ImageDraw.Draw(cell).polygon([(6, 7), (width - 1, 0), (width - 8, 9), (0, 37)], 255)
            placements.append((pos, 166, cell))
            pos += width + 12
            continue
        t = j / max(n - 1, 1)
        scale, angle, dy = {
            "beat": (1 - 0.2 * (j % 2), (-1) ** j * 10, 30 * (j % 2)),
            "hit": (1 - 0.31 * t, rng.uniform(-9, 9), -22 * sin(t * pi)),
            "rush": (0.74 + 0.26 * t, -8, 18 * sin(t * pi)),
            "fade": (1 - 0.48 * t, 8 * sin(t * pi), 38 * t),
        }[mode]
        cell = Image.new("L", (320, 320))
        l, a, r, b = f.getbbox(c)
        ImageDraw.Draw(cell).text(
            (160 - (l + r) / 2, 160 - (a + b) / 2), c, font=f, fill=255,
            stroke_width=round(190 * item.get("bold", 0.009 if mode == "hit" else 0)),
        )
        if mode == "rush":
            cell = cell.transform(cell.size, Image.Transform.AFFINE, (1, 0.32, -51, 0, 1, 0), Image.Resampling.BICUBIC)
        cell = cell.rotate(angle, Image.Resampling.BICUBIC)
        if not cell.getbbox():
            pos += 64
            continue
        cell = cell.crop(cell.getbbox())
        ratio = scale * 184 / max(max(cell.size), 165)
        cell = cell.resize((max(1, round(cell.width * ratio)), max(1, round(cell.height * ratio))), RESAMPLE)
        placements.append((pos, round(184 + dy - cell.height / 2), cell))
        pos += cell.width + round(scale * 12)
    mask = Image.new("L", (pos + 100, 408))
    for x, y, g in placements:
        mask.paste(g, (x + 38, y))
    out = Image.new("RGBA", mask.size)
    edge = mask.filter(ImageFilter.MaxFilter(5))
    for color, dx, dy, radius in [(item.get("shadow", INK), 7, 12, 15), (paper, 0, 0, 14), (ink, 0, 0, 0)]:
        if not color:
            continue
        for r in (range(radius - 2, -1, -4) if radius else [0]):
            count = max(1, r * 2)
            for k in range(count):
                a = k * 2 * pi / count
                x, y = dx + round(r * cos(a)), dy + round(r * sin(a))
                out.paste(color, (x, y, x + mask.width, y + mask.height), edge if radius else mask)
    return out.crop(out.getbbox())


def center_on(layer, stamp, x, y, angle=0):
    if angle:
        stamp = stamp.rotate(angle, Image.Resampling.BICUBIC, expand=True)
    layer.alpha_composite(stamp, (round(x - stamp.width / 2), round(y - stamp.height / 2)))


def _wobble_pts(pts, amp, rng, closed=True):
    """Apply smooth low-frequency hand-drawn organic wobble along a polyline or closed loop."""
    if amp <= 0 or len(pts) < 3:
        return pts
    n = len(pts)
    p1, p2, p3 = rng.random() * 2 * pi, rng.random() * 2 * pi, rng.random() * 2 * pi
    out = []
    for i, (px, py) in enumerate(pts):
        t = 2 * pi * i / max(1, n - (1 if closed else 0))
        prev_p = pts[(i - 1) % n] if closed else pts[max(0, i - 1)]
        next_p = pts[(i + 1) % n] if closed else pts[min(n - 1, i + 1)]
        tx, ty = next_p[0] - prev_p[0], next_p[1] - prev_p[1]
        tl = max(1e-3, hypot(tx, ty))
        nx, ny = -ty / tl, tx / tl
        disp = amp * (0.62 * sin(2 * t + p1) + 0.28 * sin(5 * t + p2) + 0.14 * sin(9 * t + p3))
        out.append((px + nx * disp, py + ny * disp))
    if closed:
        out[-1] = out[0]
    return out


def _draw_round_variable_stroke(draw, pts, color, base_width, sketch, taper_ends=False):
    """Draw a smooth round-capped variable-width stroke with zero flat-end notches."""
    n = max(1, len(pts) - 1)
    for k, (a, b) in enumerate(zip(pts, pts[1:])):
        t = (k + 0.5) / n
        taper = (0.58 + 0.52 * sin(t * pi)) if taper_ends else 1.0
        wave = 1.0 + 0.22 * sketch * sin(k * 0.42 + 1.1)
        w = max(1, round(base_width * taper * wave))
        draw.line([a, b], fill=color, width=w)
        r = w / 2.0
        if r >= 1.2:
            draw.ellipse([a[0] - r, a[1] - r, a[0] + r, a[1] + r], fill=color)
            if k == n - 1:
                draw.ellipse([b[0] - r, b[1] - r, b[0] + r, b[1] + r], fill=color)


def _sketch_poly(draw, pts, fill, outline, ow, rng, sketch):
    """Draw a filled polygon with optional organic hand-drawn wobble and smooth variable outline."""
    if sketch > 0:
        xs, ys = zip(*pts)
        span = max(1.0, hypot(max(xs) - min(xs), max(ys) - min(ys)))
        pts = _wobble_pts(pts, span * 0.032 * sketch, rng, closed=True)
    if outline and ow > 0:
        _draw_round_variable_stroke(draw, pts, outline, ow * 2, sketch * 0.6, taper_ends=False)
    draw.polygon(pts, fill=fill)


def _sketch_line(draw, pts, color, width, outline, ow, rng, sketch):
    """Draw a hand-drawn open stroke with round caps, variable pen pressure and optional outline."""
    if sketch > 0 and len(pts) >= 3:
        xs, ys = zip(*pts)
        span = max(1.0, hypot(max(xs) - min(xs), max(ys) - min(ys)))
        pts = _wobble_pts(pts, span * 0.034 * sketch, rng, closed=False)
    if outline and ow > 0:
        _draw_round_variable_stroke(draw, pts, outline, width + ow * 2, sketch * 0.5, taper_ends=sketch > 0)
    _draw_round_variable_stroke(draw, pts, color, width, sketch, taper_ends=sketch > 0)


def decorate(layer, style, w, h, ink, paper, rng, item=None):
    """Pure vector manga symbols with customizable colors and `sketch` (0..1) hand-drawn feel."""
    item = item or {}
    d = ImageDraw.Draw(layer)
    x, y = layer.width / 2, layer.height / 2
    s = min(w, h)
    outline = item.get("outline", paper)
    ow = max(1, round(s * float(item.get("line", 0.055))))
    sketch = max(0.0, min(1.0, float(item.get("sketch", 0.35))))

    if style == "spark":
        for u, v, r in ((-0.08, 0.12, 0.36), (0.30, -0.29, 0.18), (-0.36, -0.24, 0.085)):
            pts = [(x + w * (u + 0.65 * r * cos(i * pi / 32) ** 3),
                    y + h * (v + r * sin(i * pi / 32) ** 3)) for i in range(65)]
            _sketch_poly(d, pts, ink, item.get("outline", None), ow, rng, sketch)
    elif style == "rays":
        for i in range(3):
            a = -0.66 + 0.64 * i
            pts = [(x - w * 0.41, y + h * a * 0.2),
                   (x + w * 0.43, y + h * (a * 0.63 - 0.05)),
                   (x + w * 0.37, y + h * (a * 0.63 + 0.07)),
                   (x - w * 0.41, y + h * a * 0.2)]
            _sketch_poly(d, pts, ink, item.get("outline", None), ow, rng, sketch)
    elif style == "speed":
        for i in range(8):
            y0 = y + h * ((i + rng.random() * 0.4) / 8 - 0.5)
            d.polygon([(x - w * 0.49, y0),
                       (x + w * rng.uniform(0.15, 0.49), y0 - h * 0.026),
                       (x + w * 0.18, y0 + h * 0.012)], ink)
    elif style == "heart":
        # Slight hand-drawn asymmetry when sketch > 0
        skew = rng.uniform(-0.08, 0.08) * sketch
        pts = []
        for n in range(97):
            t = pi * n / 48
            hx = (16 * sin(t) ** 3) * s / 36
            hy = -(13 * cos(t) - 5 * cos(2 * t) - 2 * cos(3 * t) - cos(4 * t) + 2.2) * s / 36
            pts.append((x + hx + hy * skew, y + hy))
        _sketch_poly(d, pts, ink, outline, ow, rng, sketch)
        hl = [(x - s * 0.19 + s * 0.07 * cos(i * pi / 12), y - s * 0.18 + s * 0.055 * sin(i * pi / 12)) for i in range(25)]
        _sketch_poly(d, hl, _rgba("#ffffff", 0.78), None, 0, rng, sketch * 0.7)
    elif style == "sweat":
        skew = rng.uniform(-0.10, 0.10) * sketch
        pts = []
        for n in range(73):
            t = 2 * pi * n / 72
            px = sin(t) * (0.5 - 0.5 * cos(t)) ** 0.55 * w * 0.42
            py = (-cos(t)) * h * 0.44
            pts.append((x + px + py * skew, y + py))
        _sketch_poly(d, pts, ink, outline, ow, rng, sketch)
        hl = [(x - w * 0.09 + w * 0.05 * cos(i * pi / 12), y + h * 0.12 + h * 0.08 * sin(i * pi / 12)) for i in range(25)]
        _sketch_poly(d, hl, _rgba("#ffffff", 0.82), None, 0, rng, sketch * 0.7)
    elif style == "anger":
        r = s * 0.28
        bw = max(2, round(s * 0.09))
        for dx_s, dy_s, a0, a1 in ((-1, -1, 0, pi / 2), (1, -1, pi / 2, pi), (1, 1, pi, 3 * pi / 2), (-1, 1, 3 * pi / 2, 2 * pi)):
            cx0, cy0 = x + dx_s * r * 1.12, y + dy_s * r * 1.12
            arc = [(cx0 + r * cos(a0 + (a1 - a0) * k / 16), cy0 + r * sin(a0 + (a1 - a0) * k / 16)) for k in range(17)]
            _sketch_line(d, arc, ink, bw, outline, ow, rng, sketch)
    elif style == "breath":
        puffs = [(-0.22, 0.05, 0.34), (0.04, -0.10, 0.40), (0.24, 0.06, 0.32), (0.02, 0.14, 0.34)]
        alpha = float(item.get("paper_alpha", 0.68))
        for u, v, r in puffs:
            du = u + rng.uniform(-0.05, 0.05) * sketch
            dv = v + rng.uniform(-0.05, 0.05) * sketch
            rx, ry = w * r * (1 + rng.uniform(-0.12, 0.12) * sketch), h * r * (1 + rng.uniform(-0.12, 0.12) * sketch)
            layer.alpha_composite(_soft_ellipse(
                layer.size, [x + w * du - rx, y + h * dv - ry, x + w * du + rx, y + h * dv + ry],
                item.get("color", paper), alpha, max(2.0, s * 0.10),
            ))
    elif style == "vibe":
        bw = max(2, round(s * 0.07))
        for j in (-1, 0, 1):
            pts = []
            for k in range(25):
                t = k / 24
                px = x + j * w * 0.26 + sin(t * pi * 3) * w * 0.06
                py = y + (t - 0.5) * h * (0.86 if j == 0 else 0.62)
                pts.append((px, py))
            _sketch_line(d, pts, ink, bw, outline, ow, rng, sketch)
    elif style == "note":
        # Hand-drawn eighth note (♪)
        bw = max(2, round(s * 0.10))
        head = [(x - s * 0.14 + s * 0.17 * cos(i * pi / 16), y + s * 0.24 + s * 0.12 * sin(i * pi / 16) - s * 0.04 * cos(i * pi / 16)) for i in range(33)]
        stem = [(x + s * 0.01, y + s * 0.22 - s * 0.56 * k / 16) for k in range(17)]
        flag = [(x + s * 0.01 + s * 0.28 * sin(k * pi / 20), y - s * 0.34 + s * 0.34 * (k / 16) ** 1.2) for k in range(17)]
        _sketch_line(d, stem, ink, bw, outline, ow, rng, sketch)
        _sketch_line(d, flag, ink, max(2, round(bw * 1.15)), outline, ow, rng, sketch)
        _sketch_poly(d, head, ink, outline, ow, rng, sketch)
    elif style == "exclaim":
        # Tapered hand-drawn exclamation mark (!)
        bar = [
            (x - s * 0.11, y - s * 0.42), (x + s * 0.11, y - s * 0.42),
            (x + s * 0.065, y + s * 0.10), (x - s * 0.065, y + s * 0.10),
            (x - s * 0.11, y - s * 0.42),
        ]
        dot = [(x + s * 0.095 * cos(i * pi / 16), y + s * 0.32 + s * 0.095 * sin(i * pi / 16)) for i in range(33)]
        _sketch_poly(d, bar, ink, outline, ow, rng, sketch)
        _sketch_poly(d, dot, ink, outline, ow, rng, sketch)
    elif style == "question":
        # Hand-drawn question mark (?)
        bw = max(2, round(s * 0.14))
        curve = []
        for k in range(25):
            t = k / 24
            if t < 0.72:
                a = pi * 1.08 - (t / 0.72) * pi * 1.52
                curve.append((x + s * 0.20 * cos(a), y - s * 0.20 - s * 0.18 * sin(a)))
            else:
                u = (t - 0.72) / 0.28
                curve.append((x + s * 0.04 * (1 - u), y - s * 0.02 + s * 0.16 * u))
        dot = [(x + s * 0.09 * cos(i * pi / 16), y + s * 0.33 + s * 0.09 * sin(i * pi / 16)) for i in range(33)]
        _sketch_line(d, curve, ink, bw, outline, ow, rng, sketch)
        _sketch_poly(d, dot, ink, outline, ow, rng, sketch)
    elif style == "gloom":
        # Classic anime gloom / dread vertical hatch lines
        bw = max(1, round(s * 0.045))
        n_lines = 6
        for i in range(n_lines):
            fx = x + (i / (n_lines - 1) - 0.5) * w * 0.82
            top_j = y - h * (0.44 - rng.uniform(0, 0.14) * (0.5 + sketch))
            bot_j = y + h * (0.44 - rng.uniform(0, 0.18) * (0.5 + sketch))
            pts = [(fx + rng.uniform(-1, 1) * w * 0.015 * sketch, top_j + (bot_j - top_j) * k / 16) for k in range(17)]
            _sketch_line(d, pts, ink, bw, None, 0, rng, sketch)
    elif style == "focus":
        # Full or local manga speed/focus concentration lines converging toward focus_point
        fx_rel, fy_rel = item.get("focus_point", [0.5, 0.5])
        fcx = x + (float(fx_rel) - 0.5) * w
        fcy = y + (float(fy_rel) - 0.5) * h
        inner_r = float(item.get("inner", 0.34))
        n_rays = int(item.get("rays", 72))
        ray_w = max(1.2, s * float(item.get("ray_width", 0.012)))
        outer_span = hypot(w, h) * 0.72
        for k in range(n_rays):
            a = 2 * pi * (k + rng.uniform(-0.32, 0.32) * (0.5 + sketch)) / n_rays
            ux, uy = cos(a), sin(a)
            px_v, py_v = -uy, ux
            # Elliptical inner clear zone with organic radial jitter
            irx = w * inner_r * (1.0 + rng.uniform(-0.18, 0.22) * (0.6 + sketch * 0.7))
            iry = h * inner_r * (1.0 + rng.uniform(-0.18, 0.22) * (0.6 + sketch * 0.7))
            x_in, y_in = fcx + irx * ux, fcy + iry * uy
            x_out, y_out = fcx + outer_span * ux, fcy + outer_span * uy
            hw = ray_w * rng.uniform(0.45, 1.35) * (1.0 + 0.35 * sketch)
            if sketch > 0.15:
                # Subtle mid-bend for hand-inked concentration line feel
                mx, my = (x_in + x_out) * 0.5, (y_in + y_out) * 0.5
                bend = s * 0.008 * sketch * rng.uniform(-1, 1)
                pts = [
                    (x_in, y_in),
                    (mx + px_v * (hw * 0.45 + bend), my + py_v * (hw * 0.45 + bend)),
                    (x_out + px_v * hw, y_out + py_v * hw),
                    (x_out - px_v * hw, y_out - py_v * hw),
                    (mx - px_v * (hw * 0.45 - bend), my - py_v * (hw * 0.45 - bend)),
                    (x_in, y_in),
                ]
                d.polygon(pts, fill=ink)
            else:
                d.polygon([(x_in, y_in), (x_out + px_v * hw, y_out + py_v * hw), (x_out - px_v * hw, y_out - py_v * hw)], fill=ink)
        # Clip cleanly to box bounds
        clip = Image.new("L", layer.size, 0)
        ImageDraw.Draw(clip).rectangle([x - w / 2, y - h / 2, x + w / 2, y + h / 2], fill=255)
        a_ch = layer.getchannel("A")
        layer.putalpha(Image.composite(a_ch, Image.new("L", layer.size, 0), clip))
    elif style == "shock":
        # Classic comic lightning / electro-shock zigzag bolt
        pts = [
            (x + w * 0.12, y - h * 0.46),
            (x - w * 0.28, y - h * 0.02),
            (x + w * 0.02, y - h * 0.02),
            (x - w * 0.16, y + h * 0.46),
            (x + w * 0.28, y - h * 0.10),
            (x - w * 0.02, y - h * 0.10),
            (x + w * 0.12, y - h * 0.46),
        ]
        # Subdivide edges slightly so sketch wobble flows smoothly along bolt edges
        sub = []
        for p0, p1 in zip(pts, pts[1:]):
            for k in range(5):
                t = k / 5
                sub.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
        sub.append(pts[-1])
        _sketch_poly(d, sub, ink, outline, ow, rng, sketch)
    elif style == "puff":
        # Snort / huff twin air-puff arcs radiating outward (tsundere "hmph!" / breath burst)
        bw = max(2, round(s * 0.085))
        for sign_y, spread, length in ((-1, 0.24, 0.80), (0, 0.0, 0.92), (1, 0.24, 0.78)):
            pts = []
            for k in range(17):
                t = k / 16
                px = x - w * 0.36 + w * length * t
                # Gently curve outward like escaping air wisps
                py = y + sign_y * h * (0.08 + spread * (t ** 1.35)) - (0.04 * h * sin(t * pi) if sign_y == 0 else 0)
                pts.append((px, py))
            _sketch_line(d, pts, ink, bw, outline, ow, rng, sketch)
        # Small curling wisp puff at the tips
        for cy_off, cr in ((-0.26, 0.11), (0.26, 0.10)):
            cx0, cy0 = x + w * 0.34, y + h * cy_off
            curl = [(cx0 + s * cr * cos(a), cy0 + s * cr * sin(a)) for a in (pi * 0.2 + pi * 1.4 * k / 14 for k in range(15))]
            _sketch_line(d, curl, ink, max(2, round(bw * 0.85)), outline, ow, rng, sketch)
    else:
        raise ValueError("未知装饰 " + style)


def _render_join_group(members, plan, base, W, H, ss):
    size_ss = (W * ss, H * ss)
    tile = Image.new("RGBA", size_ss)
    d = ImageDraw.Draw(tile)
    geoms = []
    for mi, mit in members:
        style = mit.get("style", "speech")
        if style not in JOINABLE_STYLES:
            raise ValueError(f"join 暂不支持 {style}")
        _validate_text(mit)
        mx, my, mw, mh = _parse_box(mi, mit, W, H, ss)
        mtip = _parse_tail(style, mit, W, H, ss)
        ink = mit.get("ink", plan.get("ink", INK))
        paper = mit.get("paper", plan.get("paper", PAPER))
        alpha = _paper_alpha(style, mit)
        line = _default_line(style, mit, mw, mh)
        mrng = random.Random(mit.get("seed", plan.get("seed", 37) + mi))
        pts = _balloon_pts(style, mw, mh, (mx, my), mtip, mrng)
        path = face(mit, base, "impact" if style == "shout" else "marker")
        geoms.append((mit, style, mw, mh, mx, my, mtip, ink, paper, alpha, line, pts, path))

    mask = Image.new("L", size_ss, 0)
    md = ImageDraw.Draw(mask)
    for g in geoms:
        md.polygon(g[11], fill=255)
    inv_mask = ImageOps.invert(mask)

    if all(g[1] in ("caption", "tag") for g in geoms):
        bw_px = max(1, geoms[0][10])
        dilated = mask.filter(ImageFilter.MaxFilter(size=bw_px * 2 + 1))
        border_alpha = Image.composite(dilated, Image.new("L", size_ss, 0), inv_mask)
        stroke_layer = Image.new("RGBA", size_ss, (*ImageColor.getrgb(geoms[0][7]), 0))
        stroke_layer.putalpha(border_alpha)
    else:
        stroke_layer = Image.new("RGBA", size_ss, (0, 0, 0, 0))
        sd = ImageDraw.Draw(stroke_layer)
        for mit, style, mw, mh, mx, my, mtip, ink, paper, alpha, line, pts, path in geoms:
            sw = max(4, line * 2 + 1)
            if style in ("shout", "caption", "tag", "radio"):
                sd.line(pts, ink, sw, joint="curve")
            else:
                stroke(sd, pts, ink, sw, style == "whisper")
        s_alpha = stroke_layer.getchannel("A")
        stroke_layer.putalpha(Image.composite(s_alpha, Image.new("L", size_ss, 0), inv_mask))

    base_paper, base_alpha = geoms[0][8], geoms[0][9]
    fill_layer = Image.new("RGBA", size_ss, (*ImageColor.getrgb(base_paper), 0))
    fill_layer.putalpha(mask.point(lambda v: round(v * base_alpha)))
    tile.alpha_composite(fill_layer)
    tile.alpha_composite(stroke_layer)

    for mit, style, mw, mh, mx, my, mtip, ink, paper, alpha, line, pts, path in geoms:
        if mtip and style == "thought":
            _thought_dots(d, mw, mh, (mx, my), mtip, _rgba(paper, alpha), ink, line)
        stamp = typeset(mit, style, mw, mh, path, mit.get("color", ink), paper)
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
    pad_k = 1.15 if item.get("edge") else (0.98 if style in ("flash", "mist", "dark") else (0.72 if style == "double" else 0.62))
    px, py = int(pad_k * w), int(pad_k * h)
    if angle:
        px = py = int((0.98 if style in ("flash", "mist", "dark") else 0.62) * hypot(w, h))
    if tip:
        px = max(px, abs(tip[0])) + int(0.1 * abs(tip[1])) + 4
        py = max(py, abs(tip[1])) + int(0.1 * abs(tip[0])) + 4
        tip = (px + tip[0], py + tip[1])
    tile = Image.new("RGBA", (2 * px, 2 * py))
    ink = item.get("ink", plan.get("ink", INK))
    paper = item.get("paper", plan.get("paper", PAPER))
    if style in STYLES or style == "sfx":
        _validate_text(item)
        path = face(item, base, "impact" if style in ("shout", "sfx") else "marker")
    if style in STYLES:
        line = _default_line(style, item, w, h)
        balloon(tile, style, w, h, (px, py), tip, ink, paper, line, rng, _paper_alpha(style, item), item)
        text_color = item.get("color", paper if style == "dark" else ink)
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
        l, t, r, b = f.getbbox(s)
        glyph = Image.new("RGBA", (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
        d = ImageDraw.Draw(glyph)
        if halo > 0:
            d.text((pad - l, pad - t), s, font=f, fill=stroke_color, stroke_fill=stroke_color, stroke_width=halo + bold)
        d.text((pad - l, pad - t), s, font=f, fill=ink, stroke_width=bold)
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
        # Tattoos/prints normally have no white sticker outline unless explicitly requested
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
    script_dir = str(Path(__file__).resolve().parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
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
