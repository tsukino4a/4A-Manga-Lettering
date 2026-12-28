"""Surface decal projection onto anime/illustration surfaces.

Supports three modes:
  - flat:  plain alpha composite (baseline)
  - algo:  pure CV algorithm (local-axis curve + bounded Lab-luminance wrinkle displacement + lighting)
  - depth: lightweight Depth Anything V2 Small ONNX with high-precision anime detail pipeline:
           1) Local rotated tangent-plane 3D decomposition (macro tilt + pure curvature residual)
           2) Bijective geodesic arc-length UV integration (true 3D wrap-around without tearing/ghosts)
           3) 3D surface arch perspective bend + fine cloth-fold micro-warp
           4) Sharp asymmetric depth self-occlusion (foreground limbs/hair + background cliff)
           5) Material-aware foreign-object guard (keeps white hoodie drawstrings, straps, collars on top)
           6) Anime line-art preservation (black-hat morphological ink extraction layered back over decal)
           7) Chromatic RGB-ratio relighting + wet/glossy specular pass + subtle fabric/skin grain matching
"""
import math
import os
import ssl
import sys
import urllib.request
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

DEFAULT_MODEL = Path(
    os.environ.get(
        "MANGA_LETTERING_DEPTH_MODEL",
        str(Path.home() / ".cache" / "4a-manga-lettering" / "depth_anything_v2_small.onnx"),
    )
)
MODEL_URLS = (
    "https://hf-mirror.com/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx",
    "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx",
)

# Material presets for zero-friction authoring in layout.json ("surface": "cloth" | "skin" | "tattoo" | "wet")
SURFACE_PRESETS = {
    "cloth": dict(
        ink_mode="ink", shade=0.92, highlight=0.55, opacity=0.88,
        warp=11.0, bend=0.48, lineart=0.88, material_guard=0.92,
        grain=0.035, feather=0.65, color_bleed=0.18, fg_clip=0.058, bg_clip=0.105,
    ),
    "skin": dict(
        ink_mode="multiply", shade=0.86, highlight=0.88, opacity=0.86,
        warp=10.0, bend=0.44, lineart=0.85, material_guard=0.82,
        grain=0.018, feather=0.65, color_bleed=0.18, fg_clip=0.052, bg_clip=0.105,
    ),
    "tattoo": dict(
        ink_mode="multiply", shade=0.88, highlight=0.84, opacity=0.82,
        warp=10.0, bend=0.45, lineart=0.88, material_guard=0.82,
        grain=0.015, feather=0.85, color_bleed=0.26, fg_clip=0.052, bg_clip=0.105,
    ),
    "wet": dict(
        ink_mode="multiply", shade=0.86, highlight=0.95, opacity=0.86,
        warp=10.0, bend=0.45, lineart=0.88, material_guard=0.85,
        grain=0.018, feather=0.65, color_bleed=0.18, fg_clip=0.052, bg_clip=0.105,
    ),
}

_DEPTH_CACHE = {}
_LAB_CACHE = {}
_LINEART_CACHE = {}
_SESSION = None


def ensure_model(model_path=DEFAULT_MODEL, auto_download=True):
    """Return local ONNX depth model path, downloading lazily into ~/.cache on first use."""
    mp = Path(model_path)
    if mp.is_file() and mp.stat().st_size > 20_000_000:
        return mp
    if not auto_download:
        raise FileNotFoundError(
            f"未找到轻量深度模型: {mp}（可设 mode='algo' 使用纯算法，或允许自动下载）"
        )
    mp.parent.mkdir(parents=True, exist_ok=True)
    tmp = mp.with_suffix(".onnx.part")
    ctx = ssl.create_default_context()
    last_err = None
    for url in MODEL_URLS:
        print(f"[decal] 首次使用深度模式，正在下载轻量模型 (~94MB): {url}", file=sys.stderr)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "4A-Manga-Lettering/1.0"})
            with urllib.request.urlopen(req, timeout=60, context=ctx) as resp, open(tmp, "wb") as f:
                while True:
                    chunk = resp.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
            if tmp.stat().st_size > 20_000_000:
                tmp.replace(mp)
                print(f"[decal] 模型已缓存至: {mp}", file=sys.stderr)
                return mp
            tmp.unlink(missing_ok=True)
        except Exception as exc:
            last_err = exc
            tmp.unlink(missing_ok=True)
    raise RuntimeError(
        f"自动下载深度模型失败 ({last_err})。请手动放置到 {mp}，或在元素中设置 \"mode\": \"algo\" 回退纯算法。"
    )


def _get_depth_session(model_path=DEFAULT_MODEL, auto_download=True):
    global _SESSION
    if _SESSION is not None:
        return _SESSION
    import onnxruntime as ort
    mp = ensure_model(model_path, auto_download=auto_download)
    providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    avail = ort.get_available_providers()
    use = [p for p in providers if p in avail] or ["CPUExecutionProvider"]
    _SESSION = ort.InferenceSession(str(mp), providers=use)
    return _SESSION


def _img_key(rgb_u8):
    return (rgb_u8.shape, int(rgb_u8[::32, ::32].sum()), int(rgb_u8[1::47, 1::47].sum()))


def _get_lab(rgb_u8):
    """Cached float32 CIE Lab conversion shared across lineart, material guard, warp & relighting."""
    key = _img_key(rgb_u8)
    lab = _LAB_CACHE.get(key)
    if lab is None:
        lab = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2LAB).astype(np.float32)
        _LAB_CACHE[key] = lab
    return lab


def estimate_depth(rgb_u8, model_path=DEFAULT_MODEL, auto_download=True):
    """Run Depth Anything V2 Small ONNX and return normalized disparity map [0..1] (higher = closer)."""
    key = _img_key(rgb_u8)
    if key in _DEPTH_CACHE:
        return _DEPTH_CACHE[key]
    sess = _get_depth_session(model_path, auto_download=auto_download)
    inp = sess.get_inputs()[0]
    in_name = inp.name
    shape = inp.shape
    ih = shape[2] if isinstance(shape[2], int) and shape[2] > 0 else 518
    iw = shape[3] if isinstance(shape[3], int) and shape[3] > 0 else 518

    H, W = rgb_u8.shape[:2]
    img = cv2.resize(rgb_u8, (iw, ih), interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255.0
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    img = (img - mean) / std
    blob = np.transpose(img, (2, 0, 1))[None, ...]
    if "float16" in inp.type:
        blob = blob.astype(np.float16)

    out = sess.run(None, {in_name: blob})[0].astype(np.float32)
    depth = np.squeeze(out)
    depth = cv2.resize(depth, (W, H), interpolation=cv2.INTER_CUBIC)
    dmin, dmax = float(depth.min()), float(depth.max())
    depth = (depth - dmin) / max(1e-6, dmax - dmin)
    _DEPTH_CACHE[key] = depth
    return depth


def _resize_decal(decal_rgba_u8, tw, th, stretch=False):
    """Resize decal RGBA to fit (tw, th), preserving aspect ratio unless stretch=True."""
    pil = Image.fromarray(decal_rgba_u8, "RGBA")
    tw, th = max(4, int(tw)), max(4, int(th))
    if stretch:
        pil = pil.resize((tw, th), Image.Resampling.LANCZOS)
        return np.array(pil, dtype=np.float32)
    # Fit inside (tw, th) while centering on a (tw, th) transparent pad so box aspect never distorts text/symbols
    scale = min(tw / max(1, pil.width), th / max(1, pil.height))
    nw, nh = max(4, round(pil.width * scale)), max(4, round(pil.height * scale))
    resized = pil.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
    canvas.alpha_composite(resized, ((tw - nw) // 2, (th - nh) // 2))
    return np.array(canvas, dtype=np.float32)


def _fit_plane_on_patch(patch, u_coords, v_coords, rw, rh):
    """Robustly fit z = z0 + a_u * u + b_v * v on a decal-aligned patch."""
    uu = u_coords.ravel()
    vv = v_coords.ravel()
    zz = patch.ravel()
    core = (np.abs(uu) <= rw * 0.62) & (np.abs(vv) <= rh * 0.62)
    if core.sum() < 16:
        core = np.ones_like(zz, dtype=bool)
    uc, vc, zc = uu[core], vv[core], zz[core]

    z_med = float(np.median(zc))
    mad = float(np.median(np.abs(zc - z_med))) + 1e-4
    inliers = np.abs(zc - z_med) <= max(0.045, 2.8 * mad)
    if inliers.sum() < 12:
        inliers = np.ones_like(zc, dtype=bool)

    w = np.exp(-0.5 * ((uc[inliers] / max(4.0, rw * 0.50)) ** 2 + (vc[inliers] / max(4.0, rh * 0.50)) ** 2))
    A = np.stack([np.ones_like(w), uc[inliers], vc[inliers]], axis=1)
    coeffs, _, _, _ = np.linalg.lstsq(A * w[:, None], zc[inliers] * w, rcond=None)
    return float(coeffs[0]), float(coeffs[1]), float(coeffs[2])


def _geodesic_cumsum_1d(ds, center_idx, axis):
    """Integrate positive arc-length element `ds` outward from `center_idx` along `axis` (strictly monotonic)."""
    out = np.zeros_like(ds, dtype=np.float32)
    if axis == 1:
        if center_idx + 1 < ds.shape[1]:
            out[:, center_idx + 1:] = np.cumsum(ds[:, center_idx + 1:], axis=1)
        if center_idx > 0:
            left = ds[:, :center_idx][:, ::-1]
            out[:, :center_idx] = -np.cumsum(left, axis=1)[:, ::-1]
    else:
        if center_idx + 1 < ds.shape[0]:
            out[center_idx + 1:, :] = np.cumsum(ds[center_idx + 1:, :], axis=0)
        if center_idx > 0:
            top = ds[:center_idx, :][::-1, :]
            out[:center_idx, :] = -np.cumsum(top, axis=0)[::-1, :]
    return out


def _extract_lineart_base(base_rgb_u8):
    """Cached raw black-hat anime linework response [0..1] for fast multi-decal reuse."""
    key = _img_key(base_rgb_u8)
    if key in _LINEART_CACHE:
        return _LINEART_CACHE[key]
    H, W = base_rgb_u8.shape[:2]
    L = _get_lab(base_rgb_u8)[:, :, 0] / 255.0
    rad = max(2, min(5, round(min(W, H) * 0.0038)))
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (rad * 2 + 1, rad * 2 + 1))
    L_close = cv2.morphologyEx(L, cv2.MORPH_CLOSE, k)
    resp = np.clip(L_close - L, 0.0, 1.0)
    mask = np.clip((resp - 0.055) / 0.135, 0.0, 1.0) ** 1.15
    _LINEART_CACHE[key] = mask
    return mask


def _extract_foreign_fg_mask(base_rgb_u8, surface_seed_mask, ink_mode="ink", strength=0.75):
    """Detect same-depth foreign foreground strips (e.g., white hoodie drawstrings, straps, collars,
    stray colored hair, or skin adjacent to dark cloth) so prints stay UNDER them.
    Returns keep_mask in [0..1] (1 = target surface, 0 = foreign object).
    """
    H, W = base_rgb_u8.shape[:2]
    if strength <= 0 or not surface_seed_mask.any():
        return np.ones((H, W), dtype=np.float32)

    lab = _get_lab(base_rgb_u8)
    L = lab[:, :, 0] / 255.0
    a = lab[:, :, 1]
    b = lab[:, :, 2]

    Ls = L[surface_seed_mask]
    as_ = a[surface_seed_mask]
    bs_ = b[surface_seed_mask]
    L_med = float(np.median(Ls))
    a_med = float(np.median(as_))
    b_med = float(np.median(bs_))
    L_mad = float(np.median(np.abs(Ls - L_med))) + 0.015
    ab_dist_core = np.sqrt((as_ - a_med) ** 2 + (bs_ - b_med) ** 2)
    ab_mad = float(np.median(ab_dist_core)) + 2.5

    ab_dist = np.sqrt((a - a_med) ** 2 + (b - b_med) ** 2)
    ab_thresh = max(17.0, 5.2 * ab_mad) if ink_mode != "multiply" else max(22.0, 6.0 * ab_mad)
    chroma_foreign = np.clip((ab_dist - ab_thresh) / 10.0, 0.0, 1.0)

    bright_foreign = np.zeros((H, W), dtype=np.float32)
    if ink_mode != "multiply" and L_med < 0.62:
        dL = L - L_med
        l_thresh = max(0.24, 5.5 * L_mad)
        bright_foreign = np.clip((dL - l_thresh) / 0.10, 0.0, 1.0) * np.clip((L - 0.62) / 0.12, 0.0, 1.0)
        k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        bright_foreign = cv2.dilate(bright_foreign, k3, iterations=1)

    foreign = np.maximum(chroma_foreign, bright_foreign)
    k3 = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    foreign = cv2.morphologyEx(foreign, cv2.MORPH_CLOSE, k3)
    foreign = cv2.GaussianBlur(foreign, (0, 0), 0.75)

    return 1.0 - np.clip(foreign * strength, 0.0, 1.0)


def _shade_decal_layer(base_rgb_f, base_rgb_u8, decal_rgb_f, decal_a, ink_mode="ink",
                       shade_strength=0.88, highlight_strength=0.70, color_bleed=0.18,
                       opacity=0.90, extra_shade=None, lineart_strength=0.80,
                       grain=0.035, feather=0.65, seed=1337):
    """Compute the final relit, masked transparent RGBA layer `(H, W, 4)` uint8.
    Alpha-compositing this layer over `base_rgb_u8` reproduces the exact surface-projected output,
    making decals 100% compatible with --overlay and --split transparent layer exports!
    """
    H, W = base_rgb_f.shape[:2]
    L = _get_lab(base_rgb_u8)[:, :, 0] / 255.0

    mask_bool = decal_a > 0.15
    if mask_bool.any():
        l_vals = L[mask_bool]
        l_ref = max(0.22, min(0.92, float(np.percentile(l_vals, 78))))
        lit_mask = mask_bool & (L >= np.percentile(l_vals, 55)) & (L <= np.percentile(l_vals, 90))
        if lit_mask.sum() < 16:
            lit_mask = mask_bool
        ref_rgb = np.median(base_rgb_f[lit_mask], axis=0)
        ambient_rgb = np.median(base_rgb_f[mask_bool], axis=0)
    else:
        l_ref = 0.65
        ref_rgb = np.array([0.82, 0.78, 0.76], dtype=np.float32)
        ambient_rgb = ref_rgb

    rel_L = np.clip(L / l_ref, 0.20, 1.22)[:, :, None]
    rel_rgb = np.clip(base_rgb_f / np.maximum(ref_rgb[None, None, :], 0.10), 0.18, 1.26)
    rel_chroma_shade = 0.65 * rel_rgb + 0.35 * rel_L
    if extra_shade is not None:
        rel_chroma_shade = np.clip(rel_chroma_shade * extra_shade[:, :, None], 0.16, 1.24)
    shade_rgb = (1.0 - shade_strength) + shade_strength * rel_chroma_shade

    ambient_norm = ambient_rgb / max(1e-4, float(ambient_rgb.max()))
    tinted = decal_rgb_f * ((1.0 - color_bleed) + color_bleed * ambient_norm[None, None, :])

    if ink_mode == "multiply":
        mult = tinted * np.clip(base_rgb_f, 0.0, 1.0)
        lit = 0.74 * mult + 0.26 * (tinted * shade_rgb)
        if extra_shade is not None:
            lit = lit * np.clip(extra_shade, 0.72, 1.04)[:, :, None]
    else:
        lit = tinted * shade_rgb
        l_blur = cv2.GaussianBlur(L, (0, 0), 3.2)
        micro = np.clip(1.0 + (L - l_blur) * 2.1, 0.60, 1.32)
        lit = lit * micro[:, :, None]

    if grain > 0 and mask_bool.any():
        rng = np.random.default_rng(int(seed) & 0xFFFFFFFF)
        noise = rng.normal(0.0, grain, (H, W)).astype(np.float32)
        noise = cv2.GaussianBlur(noise, (0, 0), 0.7)
        lit = lit * (1.0 + noise[:, :, None])
        if ink_mode != "multiply":
            decal_a = np.clip(decal_a * (1.0 + noise * 1.4), 0.0, 1.0)

    if highlight_strength > 0 and mask_bool.any():
        hi_thresh = float(np.percentile(L[mask_bool], 76))
        hi_peak = float(np.percentile(L[mask_bool], 99.2))
        hi_span = max(0.055, hi_peak - hi_thresh)
        spec = np.clip((L - hi_thresh) / hi_span, 0.0, 1.0) ** 1.3
        bright_gate = np.clip((L - (0.30 if ink_mode == "multiply" else 0.42)) / 0.30, 0.0, 1.0)
        spec = cv2.GaussianBlur(spec * bright_gate, (0, 0), 0.85) * highlight_strength
        lit = 1.0 - (1.0 - np.clip(lit, 0.0, 1.0)) * (1.0 - spec[:, :, None] * np.clip(base_rgb_f * 1.18, 0.0, 1.0))

    a_soft = cv2.GaussianBlur(decal_a, (0, 0), feather) * opacity if feather > 0 else decal_a * opacity
    a_soft = np.clip(a_soft, 0.0, 1.0)

    if lineart_strength > 0:
        line_mask = np.clip(_extract_lineart_base(base_rgb_u8) * lineart_strength, 0.0, 1.0)
        a_soft = a_soft * (1.0 - line_mask * 0.88)

    rgba = np.empty((H, W, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(lit * 255.0, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = np.clip(a_soft * 255.0, 0, 255).astype(np.uint8)
    return rgba


def resolve_params(item):
    """Merge `surface` preset defaults with any explicit per-item overrides."""
    surface = item.get("surface", "cloth")
    if surface not in SURFACE_PRESETS:
        raise ValueError(f"未知 surface 预设: {surface}（可选: {', '.join(SURFACE_PRESETS)}）")
    cfg = dict(SURFACE_PRESETS[surface])
    for k in (
        "ink_mode", "shade", "highlight", "opacity", "warp", "bend",
        "lineart", "material_guard", "grain", "feather", "color_bleed",
        "fg_clip", "bg_clip", "curve",
    ):
        if k in item and item[k] is not None:
            cfg[k] = item[k]
    cfg.setdefault("curve", 0.14)
    return cfg


def render_decal_layer(base_rgb_u8, decal_rgba_u8, box, mode="depth", angle=0.0,
                       stretch=False, warp=10.0, curve=0.14, shade=0.88, highlight=0.72,
                       opacity=0.88, ink_mode="ink", fg_clip=0.055, bg_clip=0.105,
                       lineart=0.85, material_guard=0.88, bend=0.45, grain=0.035,
                       feather=0.65, color_bleed=0.18, seed=1337,
                       model_path=DEFAULT_MODEL, auto_download=True):
    """Project `decal_rgba_u8` onto `base_rgb_u8` and return `(layer_rgba_u8, debug_map)`."""
    H, W = base_rgb_u8.shape[:2]
    cx, cy, bw, bh = box
    cx_px, cy_px = cx * W, cy * H
    tw, th = max(8, round(bw * W)), max(8, round(bh * H))
    rw, rh = tw * 0.5, th * 0.5

    base_f = base_rgb_u8.astype(np.float32) / 255.0
    decal_res = _resize_decal(decal_rgba_u8, tw, th, stretch=stretch)

    rad = math.radians(angle)
    ca, sa = math.cos(rad), math.sin(rad)

    if mode == "flat":
        pil = Image.fromarray(decal_res.astype(np.uint8), "RGBA")
        if angle:
            pil = pil.rotate(angle, Image.Resampling.BICUBIC, expand=True)
        canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        canvas.alpha_composite(pil, (round(cx_px - pil.width / 2), round(cy_px - pil.height / 2)))
        arr = np.array(canvas, dtype=np.uint8)
        if opacity < 1.0:
            arr[:, :, 3] = np.clip(arr[:, :, 3].astype(np.float32) * opacity, 0, 255).astype(np.uint8)
        return arr, None

    grid_x, grid_y = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    rx = grid_x - cx_px
    ry = grid_y - cy_px
    u_px = rx * ca - ry * sa
    v_px = rx * sa + ry * ca
    u = u_px / rw
    v = v_px / rh

    r2 = (u / 1.38) ** 2 + (v / 1.38) ** 2
    local_win = np.clip(1.0 - np.maximum(0.0, r2 - 0.85) / 0.55, 0.0, 1.0).astype(np.float32)
    max_disp = min(warp * (min(W, H) / 1000.0), min(rw, rh) * 0.30)

    extra_shade = None
    occ_mask = np.ones((H, W), dtype=np.float32)
    debug_map = None

    if mode == "algo":
        L = _get_lab(base_rgb_u8)[:, :, 0] / 255.0
        smooth = cv2.bilateralFilter(L, 9, 0.12, 14)
        smooth = cv2.GaussianBlur(smooth, (0, 0), max(2.5, min(rw, rh) * 0.08))
        gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3, scale=1.0 / 8.0)
        gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3, scale=1.0 / 8.0)
        gu = gx * ca - gy * sa
        gv = gx * sa + gy * ca
        in_core = r2 <= 1.0
        g_scale = max(0.004, float(np.percentile(np.sqrt(gu * gu + gv * gv)[in_core], 85)) if in_core.any() else 0.01)

        du_fold = -np.tanh(gu / (g_scale * 1.6)) * max_disp * 0.70 * local_win
        dv_fold = -np.tanh(gv / (g_scale * 1.6)) * max_disp * 0.70 * local_win
        du_cyl = (np.clip(u, -1.3, 1.3) ** 3) * (rw * 0.14) * curve * local_win
        dv_cyl = (np.clip(u, -1.3, 1.3) ** 2) * (rh * 0.10) * curve * local_win

        src_u = u_px + du_cyl + du_fold + rw
        src_v = v_px + dv_cyl + dv_fold + rh
        debug_map = (np.clip(smooth, 0, 1) * 255).astype(np.uint8)

    elif mode == "depth":
        depth = estimate_depth(base_rgb_u8, model_path=model_path, auto_download=auto_download)

        pad_u = int(math.ceil(rw * 1.55))
        pad_v = int(math.ceil(rh * 1.55))
        pu_vec = np.arange(-pad_u, pad_u + 1, dtype=np.float32)
        pv_vec = np.arange(-pad_v, pad_v + 1, dtype=np.float32)
        pu_grid, pv_grid = np.meshgrid(pu_vec, pv_vec)
        px_grid = cx_px + pu_grid * ca + pv_grid * sa
        py_grid = cy_px - pu_grid * sa + pv_grid * ca

        d_patch_raw = cv2.remap(depth, px_grid, py_grid, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        d_patch_sm = cv2.GaussianBlur(d_patch_raw, (0, 0), max(2.2, min(rw, rh) * 0.065))

        z0, a_u, b_v = _fit_plane_on_patch(d_patch_sm, pu_grid, pv_grid, rw, rh)
        z_plane_p = z0 + a_u * pu_grid + b_v * pv_grid
        z_res_p = d_patch_sm - z_plane_p

        z_surf = np.clip(z_res_p, -bg_clip * 0.85, fg_clip * 0.85)
        z_surf = cv2.GaussianBlur(z_surf, (0, 0), max(2.0, min(rw, rh) * 0.055))

        z_phys_scale = min(W, H) * (0.95 + 0.08 * warp)
        dz_du = cv2.Sobel(z_surf, cv2.CV_32F, 1, 0, ksize=3, scale=1.0 / 8.0)
        dz_dv = cv2.Sobel(z_surf, cv2.CV_32F, 0, 1, ksize=3, scale=1.0 / 8.0)
        slope_u_tot = np.clip((a_u * 0.65 + dz_du) * z_phys_scale, -1.65, 1.65)
        slope_v_tot = np.clip((b_v * 0.65 + dz_dv) * z_phys_scale, -1.50, 1.50)

        ds_u = np.sqrt(1.0 + slope_u_tot * slope_u_tot).astype(np.float32)
        ds_v = np.sqrt(1.0 + slope_v_tot * slope_v_tot).astype(np.float32)
        S_u = _geodesic_cumsum_1d(ds_u, pad_u, axis=1)
        S_v = _geodesic_cumsum_1d(ds_v, pad_v, axis=0)

        center_ds_u = float(ds_u[pad_v, pad_u])
        center_ds_v = float(ds_v[pad_v, pad_u])
        S_u = S_u / max(1.0, center_ds_u * 0.85)
        S_v = S_v / max(1.0, center_ds_v * 0.85)

        tilt_u_norm = float(np.tanh(a_u * rw * 6.5))
        tilt_v_norm = float(np.tanh(b_v * rh * 6.5))
        persp = np.clip(-(a_u * pu_grid + b_v * pv_grid) / 0.22, -0.14, 0.18)
        arch_amp = min(rw, rh) * bend * 2.4
        patch_src_u = S_u * (1.0 + persp * 0.35) + z_surf * arch_amp * tilt_u_norm
        patch_src_v = S_v * (1.0 + persp * 0.35) + z_surf * arch_amp * tilt_v_norm

        L_full = _get_lab(base_rgb_u8)[:, :, 0] / 255.0
        L_patch = cv2.remap(L_full, px_grid, py_grid, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        L_sm = cv2.GaussianBlur(cv2.bilateralFilter(L_patch, 7, 0.10, 9), (0, 0), max(1.6, min(rw, rh) * 0.035))
        lgu = cv2.Sobel(L_sm, cv2.CV_32F, 1, 0, ksize=3, scale=1.0 / 8.0)
        lgv = cv2.Sobel(L_sm, cv2.CV_32F, 0, 1, ksize=3, scale=1.0 / 8.0)
        lg_scale = max(0.008, float(np.percentile(np.sqrt(lgu * lgu + lgv * lgv), 85)))
        micro_amp = max_disp * (0.28 if ink_mode != "multiply" else 0.16)
        patch_src_u = patch_src_u - np.tanh(lgu / (lg_scale * 2.0)) * micro_amp
        patch_src_v = patch_src_v - np.tanh(lgv / (lg_scale * 2.0)) * micro_amp

        idx_u = u_px + pad_u
        idx_v = v_px + pad_v
        src_u = cv2.remap(patch_src_u, idx_u, idx_v, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=-9999.0) + rw
        src_v = cv2.remap(patch_src_v, idx_u, idx_v, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=-9999.0) + rh

        nz_patch = 1.0 / np.sqrt((dz_du * z_phys_scale * 0.9) ** 2 + (dz_dv * z_phys_scale * 0.9) ** 2 + 1.0)
        extra_shade_p = 0.80 + 0.24 * nz_patch
        extra_shade = cv2.remap(extra_shade_p, idx_u, idx_v, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)

        z_plane_full = z0 + a_u * u_px + b_v * v_px
        z_res_full = depth - z_plane_full
        fg_mask = np.clip(1.0 - (z_res_full - fg_clip * 0.68) / max(1e-3, fg_clip * 0.48), 0.0, 1.0)
        bg_mask = np.clip(1.0 - (-z_res_full - bg_clip * 0.68) / max(1e-3, bg_clip * 0.48), 0.0, 1.0)
        depth_occ = cv2.GaussianBlur(fg_mask * bg_mask, (0, 0), 0.75)

        seed_mask = (r2 <= 0.75) & (depth_occ > 0.75)
        mat_keep = _extract_foreign_fg_mask(base_rgb_u8, seed_mask, ink_mode=ink_mode, strength=material_guard)
        occ_mask = depth_occ * mat_keep

        debug_map = (np.clip(depth, 0, 1) * 255).astype(np.uint8)
    else:
        raise ValueError(f"未知 decal mode: {mode}（可选: depth / algo / flat）")

    warped = cv2.remap(
        decal_res, src_u.astype(np.float32), src_v.astype(np.float32),
        interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0, 0),
    )
    decal_rgb_f = warped[:, :, :3] / 255.0
    decal_a = (warped[:, :, 3] / 255.0) * occ_mask * (local_win > 0.02).astype(np.float32)

    layer_rgba = _shade_decal_layer(
        base_f, base_rgb_u8, decal_rgb_f, decal_a,
        ink_mode=ink_mode, shade_strength=shade,
        highlight_strength=highlight, color_bleed=color_bleed,
        opacity=opacity, extra_shade=extra_shade,
        lineart_strength=lineart if mode == "depth" else 0.0,
        grain=grain if mode == "depth" else 0.0,
        feather=feather, seed=seed,
    )
    return layer_rgba, debug_map


def apply_decal(base_rgb_u8, decal_rgba_u8, box, **kwargs):
    """Convenience wrapper that projects a decal and composites it directly onto `base_rgb_u8`."""
    layer_rgba, debug_map = render_decal_layer(base_rgb_u8, decal_rgba_u8, box, **kwargs)
    a = layer_rgba[:, :, 3:4].astype(np.float32) / 255.0
    out = base_rgb_u8.astype(np.float32) * (1.0 - a) + layer_rgba[:, :, :3].astype(np.float32) * a
    return np.clip(out, 0, 255).astype(np.uint8), debug_map
