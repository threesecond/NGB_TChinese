# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow", "numpy", "opencv-python-headless"]
# ///
"""
NGB 繁中化 地圖建置工具：
  1. 讀取 translation/map_labels.json 與 _fonts/LXGWWenKaiTC-Medium.ttf。
  2. 從原版 spr.afs 讀取全部 6 語系地圖，精準擦除日文標註並保留 100% 牆線／箭頭／羊皮紙紋理。
  3. 以霞鶩文楷 TC Medium（加微斜手寫傾角，並自動對齊各張地圖原墨色）繪製繁體中文標註，
     輸出至 NGB_TChinese/images/zh/maps/（50 張 512x512 RGBA PNG）。
  4. 加 --pack 時，將 50 張繁中地圖量化編碼為 P8 swizzle XPR0，原地寫入 userdata\\mods\\spr.afs
     的 ys_1fj.spr ～ vglmpupj.spr（若 mods\\spr.afs 已存在則保留其中既有的字表／文字／標題圖修改）。

用法（在專案根目錄）：
  uv run --script NGB_TChinese/tools/build_maps.py                 # 產生 50 張繁中地圖 PNG 與預覽圖
  uv run --script NGB_TChinese/tools/build_maps.py --only 1,12,50  # 只重建指定圖號
  uv run --script NGB_TChinese/tools/build_maps.py --pack          # 產生 PNG 並寫入 userdata\\mods\\spr.afs
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import struct
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TCH = os.path.join(ROOT, "NGB_TChinese")
TOOLS = os.path.join(TCH, "tools")
LABELS_JSON = os.path.join(TCH, "translation", "map_labels.json")
FONT_PATH = os.path.join(TCH, "_fonts", "LXGWWenKaiTC-Medium.ttf")
OUT_ZH_MAPS = os.path.join(TCH, "images", "zh", "maps")
PREVIEW_DIR = os.path.join(os.environ.get("TEMP", os.path.join(TCH, "build")), "ngb_map_preview")

GAME_DIR = os.environ.get("NGB_GAME_DIR", r"C:\XboxGames\NinjaGaidenBlack")
GAME_SPR = os.path.join(GAME_DIR, "userdata", "game", "spr.afs")
MOD_SPR = os.path.join(GAME_DIR, "userdata", "mods", "spr.afs")

sys.path.insert(0, TOOLS)
import extract_images as E  # noqa: E402

# spr.afs 中 6 語系地圖的起始子檔索引（各 50 張，順序一一對應）
LANG_BASES = (159, 209, 417, 467, 517, 567)  # EN, JP, FR, DE, IT, ES


def sample_ink_color(stack_rgba: np.ndarray, boxes: list[list[int]]) -> tuple[int, int, int]:
    """從原版日文地圖的文字像素取中位深墨色（略偏向深端以保清晰度）。"""
    rgb = stack_rgba[..., :3].astype(np.float32)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    other_lum = np.concatenate([lum[0:1], lum[2:]], axis=0)
    ref_lum = np.sort(other_lum, axis=0)[3]  # 5 語系第 2 亮
    samples = []
    for x0, y0, x1, y1 in boxes:
        diff = ref_lum[y0:y1, x0:x1] - lum[1, y0:y1, x0:x1]
        m = (diff > 28.0) & (stack_rgba[1, y0:y1, x0:x1, 3] > 200)
        if m.any():
            samples.append(rgb[1, y0:y1, x0:x1][m])
    if not samples:
        return (34, 24, 15)
    pts = np.concatenate(samples, axis=0)
    # 取亮度最低的 30%（避開抗鋸齒邊緣的羊皮紙混色）
    pl = 0.299 * pts[:, 0] + 0.587 * pts[:, 1] + 0.114 * pts[:, 2]
    core = pts[pl <= np.percentile(pl, 30)]
    med = np.median(core, axis=0)
    return (int(np.clip(med[0], 10, 90)), int(np.clip(med[1], 8, 70)), int(np.clip(med[2], 6, 55)))


def clean_map_multilang(stack_rgba: np.ndarray, boxes: list[list[int]]) -> np.ndarray:
    """
    Maps #01-#47：嚴格在每個 erase 框內擦除日文文字。
    - 用非日文 5 語系中的第 2 亮像素覆蓋日文深色墨水（可同時避開外語深字與單一歐語亮光暈）。
    - 全 6 語系都為深色的地圖牆線／箭頭／門不受影響。
    - 僅對直接緊貼日文墨水且小面積（<= 45 px）的重疊殘點做 Telea 修補。
    """
    res = stack_rgba[1].copy()
    rgb = stack_rgba[..., :3].astype(np.float32)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    other_rgb = np.concatenate([rgb[0:1], rgb[2:]], axis=0)  # (5, 512, 512, 3)
    other_lum = np.concatenate([lum[0:1], lum[2:]], axis=0)  # (5, 512, 512)

    for x0, y0, x1, y1 in boxes:
        o_lum = other_lum[:, y0:y1, x0:x1]
        o_rgb = other_rgb[:, y0:y1, x0:x1, :]
        jp_rgb = rgb[1, y0:y1, x0:x1, :]
        jp_lum = lum[1, y0:y1, x0:x1]

        order = np.argsort(o_lum, axis=0)
        idx2 = order[3]  # 5 個非日文語系中第 2 亮
        yy, xx = np.indices(idx2.shape)
        ref_rgb = o_rgb[idx2, yy, xx]
        ref_lum = o_lum[idx2, yy, xx]

        jp_text = (ref_lum - jp_lum) > 8.0
        # 擴張 1px 以清掉日文字抗鋸齒淡邊（但只在比 ref_lum 暗至少 3 的像素上）
        jp_dil1 = cv2.dilate(jp_text.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        replace_mask = jp_text | (jp_dil1 & ((ref_lum - jp_lum) > 3.0))

        patch = jp_rgb.copy()
        patch[replace_mask] = ref_rgb[replace_mask]

        # 處理極少數 5+ 語系重疊處的深色殘點（僅小連通元件，絕不動牆線）
        spread = lum[:, y0:y1, x0:x1].max(axis=0) - lum[:, y0:y1, x0:x1].min(axis=0)
        patch_lum = 0.299 * patch[..., 0] + 0.587 * patch[..., 1] + 0.114 * patch[..., 2]
        bg_local = cv2.medianBlur(np.clip(patch_lum, 0, 255).astype(np.uint8), 11).astype(np.float32)
        jp_near = cv2.dilate(jp_text.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        cand = jp_near & ((bg_local - patch_lum) > 22.0) & (spread > 15.0)
        n_l, lbls, stats, _ = cv2.connectedComponentsWithStats(cand.astype(np.uint8), connectivity=8)
        tiny = np.zeros_like(cand, dtype=np.uint8)
        for li in range(1, n_l):
            if stats[li, cv2.CC_STAT_AREA] <= 45:
                tiny[lbls == li] = 255
        if tiny.any():
            tiny = cv2.dilate(tiny, np.ones((3, 3), np.uint8))
            patch = cv2.inpaint(np.clip(patch, 0, 255).astype(np.uint8), tiny, 3, cv2.INPAINT_TELEA).astype(np.float32)

        res[y0:y1, x0:x1, :3] = np.clip(patch, 0, 255).astype(np.uint8)
    return res


def clean_map_inpaint_sepia(stack_rgba: np.ndarray, boxes: list[list[int]]) -> np.ndarray:
    """Maps #48-#49：標註皆落在開放羊皮紙上，框內以局部中位數偵測棕墨像素並以 Telea 修補。"""
    res = stack_rgba[1].copy()
    full_lum = (0.299 * res[..., 0] + 0.587 * res[..., 1] + 0.114 * res[..., 2]).astype(np.uint8)
    # 用大窗口局部背景亮度（只取周邊羊皮紙的亮部估計），避免暗邊框誤判
    bg_local = cv2.morphologyEx(full_lum, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))
    bg_local = cv2.medianBlur(bg_local, 15).astype(np.float32)

    for x0, y0, x1, y1 in boxes:
        px0, py0 = max(0, x0 - 10), max(0, y0 - 10)
        px1, py1 = min(512, x1 + 10), min(512, y1 + 10)
        sub = res[py0:py1, px0:px1, :3].copy()
        iy0, iy1 = y0 - py0, y1 - py0
        ix0, ix1 = x0 - px0, x1 - px0

        inner_lum = full_lum[y0:y1, x0:x1].astype(np.float32)
        inner_bg = bg_local[y0:y1, x0:x1]
        mask = np.zeros(sub.shape[:2], dtype=np.uint8)
        inner = (inner_bg - inner_lum) > 15.0
        mask[iy0:iy1, ix0:ix1] = inner.astype(np.uint8) * 255
        mask = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=1)
        if mask.any():
            repaired = cv2.inpaint(sub, mask, 4, cv2.INPAINT_TELEA)
            res[y0:y1, x0:x1, :3] = repaired[iy0:iy1, ix0:ix1]
    return res


def clean_map50(stack_rgba: np.ndarray, boxes: list[list[int]]) -> np.ndarray:
    """
    Map #50（維戈爾帝都導覽地圖）：黑字＋金黃外光暈。
    - 嚴格在各標註 erase 框內處理：同時偵測黑字與金黃光暈像素。
    - 優先從 5 個非日文語系挑選「非黑字且非金黃光暈」的乾淨像素；
      若 6 語系皆重疊文字／光暈／底線，則以局部 Telea 修補。
    """
    res = stack_rgba[1].copy()
    rgb = stack_rgba[..., :3].astype(np.float32)
    lum = 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
    yell = rgb[..., 0] - rgb[..., 2]  # 金黃光暈 R-B 極高（>75），正常羊皮紙約 40~65，灰岩約 15~38
    other_rgb = np.concatenate([rgb[0:1], rgb[2:]], axis=0)
    other_lum = np.concatenate([lum[0:1], lum[2:]], axis=0)
    other_yell = np.concatenate([yell[0:1], yell[2:]], axis=0)

    for x0, y0, x1, y1 in boxes:
        px0, py0 = max(0, x0 - 8), max(0, y0 - 8)
        px1, py1 = min(512, x1 + 8), min(512, y1 + 8)
        ix0, ix1, iy0, iy1 = x0 - px0, x1 - px0, y0 - py0, y1 - py0

        jp_sub = rgb[1, y0:y1, x0:x1]
        jp_lum = lum[1, y0:y1, x0:x1]
        jp_yell = yell[1, y0:y1, x0:x1]
        o_sub = other_rgb[:, y0:y1, x0:x1]
        o_lum = other_lum[:, y0:y1, x0:x1]
        o_yell = other_yell[:, y0:y1, x0:x1]

        all_sub = rgb[:, y0:y1, x0:x1]
        spread = all_sub.max(axis=0).max(axis=-1) - all_sub.min(axis=0).min(axis=-1)

        # 偵測 JP 標註像素（黑字或金黃光暈）：與多數其他語系不同，或本身是黑字／強黃光暈
        dists_to_other = np.linalg.norm(o_sub - jp_sub[None], axis=-1)  # (5, h, w)
        med_dist = np.median(dists_to_other, axis=0)
        is_jp_dark = (jp_lum < 78.0) & (o_lum.max(axis=0) > jp_lum + 18.0)
        is_jp_halo = (jp_yell > 72.0) & (jp_lum > 155.0) & (o_yell.min(axis=0) < jp_yell - 10.0)
        is_jp_mark = (med_dist > 11.0) | is_jp_dark | is_jp_halo

        # 擴張 1px 以吃掉金黃光暈最外圈淡邊（僅限 spread > 12 的變動像素）
        is_jp_mark = is_jp_mark | ((cv2.dilate(is_jp_mark.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0) & (spread > 14.0))

        h, w = jp_lum.shape
        patch = jp_sub.copy()
        still_dirty = np.zeros((h, w), dtype=np.uint8)

        for ry in range(h):
            for rx in range(w):
                if not is_jp_mark[ry, rx]:
                    # 6 語系剛好重疊黑字／底線或重疊光暈的點
                    if spread[ry, rx] > 18.0 and (jp_lum[ry, rx] < 72.0 or (jp_yell[ry, rx] > 80.0 and jp_lum[ry, rx] > 175.0)):
                        still_dirty[ry, rx] = 255
                    continue
                cands = o_sub[:, ry, rx]
                clums = o_lum[:, ry, rx]
                cyells = o_yell[:, ry, rx]
                # 排除其他語系的黑字（相對該處最亮值暗很多）與金黃光暈（高黃度＋高亮度）
                max_l = float(clums.max())
                min_y = float(cyells.min())
                valid = [
                    i for i in range(5)
                    if not (clums[i] < 68.0 and max_l > 95.0)
                    and not (cyells[i] > 74.0 and clums[i] > 160.0 and cyells[i] > min_y + 8.0)
                ]
                if len(valid) >= 2:
                    vc = cands[valid]
                    dists = np.linalg.norm(vc[:, None, :] - vc[None, :, :], axis=-1).sum(axis=1)
                    patch[ry, rx] = vc[int(np.argmin(dists))]
                elif len(valid) == 1:
                    patch[ry, rx] = cands[valid[0]]
                else:
                    still_dirty[ry, rx] = 255

        # 開放羊皮紙大標（泰隆、德沃克、札爾康、軍供給基地）：再掃一次殘留底線／黑字／強黃光暈
        if (x1 - x0) >= 100 and (y1 - y0) >= 26:
            p_lum = 0.299 * patch[..., 0] + 0.587 * patch[..., 1] + 0.114 * patch[..., 2]
            p_yell = patch[..., 0] - patch[..., 2]
            if y0 in (124, 358):  # 純羊皮紙區（泰隆、德沃克）
                bg_est = float(np.percentile(p_lum, 70))
                still_dirty[(bg_est - p_lum) > 22.0] = 255
                still_dirty[(p_yell > 78.0) & (p_lum > 185.0)] = 255
            else:  # 札爾康、軍供給基地（僅清除殘留強黃光暈與深黑字底線，不動背景邊界線）
                still_dirty[(p_yell > 80.0) & (p_lum > 170.0) & (spread > 15.0)] = 255
                still_dirty[(p_lum < 62.0) & (spread > 15.0)] = 255

        if still_dirty.any():
            full_sub = res[py0:py1, px0:px1, :3].copy()
            full_sub[iy0:iy1, ix0:ix1] = np.clip(patch, 0, 255).astype(np.uint8)
            full_mask = np.zeros(full_sub.shape[:2], dtype=np.uint8)
            full_mask[iy0:iy1, ix0:ix1] = cv2.dilate(still_dirty, np.ones((3, 3), np.uint8))
            repaired = cv2.inpaint(full_sub, full_mask, 4, cv2.INPAINT_TELEA)
            res[y0:y1, x0:x1, :3] = repaired[iy0:iy1, ix0:ix1]
        else:
            res[y0:y1, x0:x1, :3] = np.clip(patch, 0, 255).astype(np.uint8)
    return res


def render_label_layer(
    font_cache: dict[int, ImageFont.FreeTypeFont],
    text: str,
    size: int,
    color: tuple[int, int, int],
    slant: float = 0.16,
    align: str = "center",
    underline: bool = False,
    halo: bool = False,
    alpha: int = 235,
) -> Image.Image:
    """繪製單筆標註圖層（支援多行、微斜手寫傾角、底線、淺黃光暈）。"""
    if size not in font_cache:
        font_cache[size] = ImageFont.truetype(FONT_PATH, size)
    fnt = font_cache[size]
    lines = text.split("\n")
    line_gap = max(2, int(size * 0.18))

    # 計算各行尺寸
    boxes = [fnt.getbbox(ln) for ln in lines]
    l_ws = [b[2] - b[0] for b in boxes]
    l_hs = [b[3] - b[1] for b in boxes]
    max_w = max(l_ws) if l_ws else 1
    total_h = sum(l_hs) + line_gap * (len(lines) - 1) + (5 if underline else 0)

    pad = 10
    shear_extra = int(abs(slant) * total_h) + 6
    cw = max_w + pad * 2 + shear_extra
    ch = total_h + pad * 2

    def draw_lines(draw_obj: ImageDraw.ImageDraw, fill_rgba: tuple[int, int, int, int], dx: int = 0, dy: int = 0, lw_add: int = 0):
        cur_y = pad + dy
        for ln, (l, t, r, b), lw, lh in zip(lines, boxes, l_ws, l_hs):
            if align == "left":
                lx = pad + shear_extra // 2
            elif align == "right":
                lx = pad + shear_extra // 2 + (max_w - lw)
            else:
                lx = pad + shear_extra // 2 + (max_w - lw) // 2
            draw_obj.text((lx - l + dx, cur_y - t), ln, font=fnt, fill=fill_rgba)
            cur_y += lh + line_gap
        if underline:
            uy = pad + sum(l_hs) + line_gap * (len(lines) - 1) + 3 + dy
            ux0 = pad + shear_extra // 2 - 2 + dx
            ux1 = pad + shear_extra // 2 + max_w + 2 + dx
            draw_obj.line([(ux0, uy), (ux1, uy)], fill=fill_rgba, width=max(1, size // 14) + lw_add)

    # 先繪製文字（與可選外發光）
    text_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    draw_lines(ImageDraw.Draw(text_layer), (*color, alpha))

    if slant != 0.0:
        text_layer = text_layer.transform(
            (cw, ch),
            Image.Transform.AFFINE,
            (1, slant, -slant * ch * 0.5, 0, 1, 0),
            resample=Image.Resampling.BICUBIC,
        )

    if halo:
        # 淺米黃柔和外發光（對應 Map #50 原版風格）
        halo_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
        hdr = ImageDraw.Draw(halo_layer)
        halo_col = (248, 234, 178, 220)
        for ox in (-2, -1, 0, 1, 2):
            for oy in (-2, -1, 0, 1, 2):
                if ox * ox + oy * oy <= 5:
                    draw_lines(hdr, halo_col, dx=ox, dy=oy, lw_add=1)
        if slant != 0.0:
            halo_layer = halo_layer.transform(
                (cw, ch),
                Image.Transform.AFFINE,
                (1, slant, -slant * ch * 0.5, 0, 1, 0),
                resample=Image.Resampling.BICUBIC,
            )
        halo_layer = halo_layer.filter(ImageFilter.GaussianBlur(radius=1.4))
        halo_layer.alpha_composite(text_layer)
        return halo_layer

    return text_layer


def spr_encode_map(spr: bytes, rgba: Image.Image) -> bytes:
    """
    將 512x512 RGBA 地圖編碼回 P8 swizzled XPR0（保留透明邊緣色索引，原地同大小寫回）。
    """
    hdr = struct.unpack_from("<I", spr, 8)[0]
    tex = pal = None
    for o in range(0xC, hdr - 12, 4):
        c = struct.unpack_from("<I", spr, o)[0]
        if (c & 0xFFFF00FF) == 0x00040001 and tex is None:
            data, _l, fmt = struct.unpack_from("<III", spr, o + 4)
            tex = (data, fmt)
        if (c & 0xFFFF00FF) == 0x00830001 and pal is None:
            pal = struct.unpack_from("<I", spr, o + 4)[0]
    assert tex is not None and pal is not None
    data, fmt = tex
    assert (fmt >> 8) & 0xFF == 0x0B, "不是 P8 貼圖"
    w, h = 1 << ((fmt >> 20) & 0xF), 1 << ((fmt >> 24) & 0xF)
    assert rgba.size == (w, h)

    # FASTOCTREE 支援 RGBA（能保留半透明／全透明羊皮紙外緣）
    q = rgba.quantize(colors=256, method=Image.Quantize.FASTOCTREE)
    palette = (q.getpalette(rawmode="RGBA") or [])[:1024]
    palette += [0] * (1024 - len(palette))

    out = bytearray(spr)
    sw = E.swizzle_table(w, h)
    idx_bytes = q.tobytes()
    base = hdr + data
    for linear_i, sw_i in enumerate(sw):
        out[base + sw_i] = idx_bytes[linear_i]
    for i in range(256):
        r, g, b, a = palette[i * 4 : i * 4 + 4]
        out[hdr + pal + i * 4 : hdr + pal + i * 4 + 4] = bytes((b, g, r, a))
    return bytes(out)


def pack_into_mods_spr(maps_spec: list[dict]) -> None:
    """將 NGB_TChinese/images/zh/maps/*.png 寫入 userdata\\mods\\spr.afs 的日文地圖子檔。"""
    src_afs = MOD_SPR if os.path.exists(MOD_SPR) else GAME_SPR
    with open(src_afs, "rb") as f:
        afs = bytearray(f.read())
    n = struct.unpack_from("<I", afs, 4)[0]
    ents = [struct.unpack_from("<II", afs, 8 + 8 * i) for i in range(n)]
    doff = struct.unpack_from("<I", afs, 8 + 8 * n)[0]
    members = {}
    for i, (o, s) in enumerate(ents):
        nm = afs[doff + 48 * i : doff + 48 * i + 32].rstrip(b"\0").decode("latin-1").lower()
        members[nm] = (o, s)

    packed = 0
    for m in maps_spec:
        jp_spr = m["jp_spr"].lower()
        png_path = os.path.join(OUT_ZH_MAPS, f"{m['num']:02d}_{m['jp_spr'][:-4]}.png")
        if not os.path.exists(png_path):
            raise FileNotFoundError(f"缺少繁中地圖 PNG：{png_path}")
        o, s = members[jp_spr]
        orig_spr = bytes(afs[o : o + s])
        rgba = Image.open(png_path).convert("RGBA")
        new_spr = spr_encode_map(orig_spr, rgba)
        assert len(new_spr) == s, f"{jp_spr} 大小不符：{len(new_spr)} != {s}"
        afs[o : o + s] = new_spr
        packed += 1

    os.makedirs(os.path.dirname(MOD_SPR), exist_ok=True)
    tmp_out = MOD_SPR + ".tmp"
    with open(tmp_out, "wb") as f:
        f.write(afs)
    shutil.move(tmp_out, MOD_SPR)
    print(f"已寫入 {packed} 張繁中地圖至：{MOD_SPR}（來源基底：{src_afs}，總大小 {len(afs):,} bytes）")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="只處理指定圖號，例如 1,12,48,49,50")
    ap.add_argument("--pack", action="store_true", help="產生 PNG 後寫回 userdata\\mods\\spr.afs")
    ap.add_argument("--pack-only", action="store_true", help="直接將既有 images/zh/maps/*.png 寫回 userdata\\mods\\spr.afs")
    ap.add_argument("--no-preview", action="store_true", help="不產生對照預覽頁")
    args = ap.parse_args()

    with open(LABELS_JSON, encoding="utf-8") as f:
        maps_spec = json.load(f)

    if args.pack_only:
        pack_into_mods_spr(maps_spec)
        return

    only_set = None
    if args.only:
        only_set = {int(x.strip()) for x in args.only.split(",") if x.strip()}

    os.makedirs(OUT_ZH_MAPS, exist_ok=True)
    os.makedirs(PREVIEW_DIR, exist_ok=True)

    items, _ = E.read_afs(GAME_SPR)
    font_cache: dict[int, ImageFont.FreeTypeFont] = {}
    ui_font = ImageFont.truetype(r"C:\Windows\Fonts\msjhbd.ttc", 14)

    built_pairs: list[tuple[int, str, Image.Image, Image.Image]] = []

    for m in maps_spec:
        num = m["num"]
        if only_set and num not in only_set:
            continue
        k = num - 1
        jp_spr = m["jp_spr"]
        mode = m.get("mode", "multilang")
        boxes = [lb["erase"] for lb in m["labels"]]

        # 解碼 6 語系原圖
        imgs = [np.array(E.decode_spr(items[b + k][2])[0][1], dtype=np.uint8) for b in LANG_BASES]
        stack = np.stack(imgs, axis=0)

        # 步驟 1：去字取得乾淨底圖
        if mode == "inpaint_sepia":
            cleaned = clean_map_inpaint_sepia(stack, boxes)
        elif mode == "map50":
            cleaned = clean_map50(stack, boxes)
        else:
            cleaned = clean_map_multilang(stack, boxes)

        # 自動取樣該張地圖原版日文墨色
        auto_ink = sample_ink_color(stack, boxes) if mode == "multilang" else (78, 38, 8)

        # 步驟 2：繪製繁體中文標註
        canvas = Image.fromarray(cleaned, "RGBA")
        orig_alpha = stack[1, ..., 3]

        for lb in m["labels"]:
            color = tuple(lb["color"]) if "color" in lb else auto_ink
            layer = render_label_layer(
                font_cache=font_cache,
                text=lb["zh"],
                size=lb.get("size", 15),
                color=color,
                slant=lb.get("slant", 0.16),
                align=lb.get("align", "center"),
                underline=lb.get("underline", False),
                halo=lb.get("halo", False),
                alpha=245 if lb.get("halo") else 232,
            )
            lw, lh = layer.size
            align = lb.get("align", "center")
            if align == "right":
                px = lb["x"] - lw + 10
            elif align == "left":
                px = lb["x"] - 10
            else:
                px = lb["x"] - lw // 2
            py = lb["y"] - lh // 2
            # 確保不超出 512x512 邊界
            px = max(-4, min(512 - lw + 4, px))
            py = max(-4, min(512 - lh + 4, py))
            canvas.alpha_composite(layer, (px, py))

        # 還原原圖精確 alpha 遮罩（保持羊皮紙外緣透明輪廓不變）
        arr = np.array(canvas, dtype=np.uint8)
        arr[..., 3] = orig_alpha
        final_im = Image.fromarray(arr, "RGBA")

        out_png = os.path.join(OUT_ZH_MAPS, f"{num:02d}_{jp_spr[:-4]}.png")
        final_im.save(out_png)
        built_pairs.append((num, jp_spr, Image.fromarray(stack[1], "RGBA"), final_im))

    print(f"已產生 {len(built_pairs)} 張繁中地圖：{OUT_ZH_MAPS}")

    # 產生 JP vs ZH 並排預覽頁（每 5 張一頁，方便逐張檢視）
    if not args.no_preview and built_pairs:
        for gi in range(0, len(built_pairs), 5):
            chunk = built_pairs[gi : gi + 5]
            sheet = Image.new("RGB", (1024, 536 * len(chunk)), (20, 20, 24))
            dr = ImageDraw.Draw(sheet)
            for idx_c, (num, jp_spr, jp_im, zh_im) in enumerate(chunk):
                y0 = idx_c * 536
                dr.text((8, y0 + 4), f"#{num:02d} JP 原圖：{jp_spr}", fill=(255, 230, 120), font=ui_font)
                dr.text((520, y0 + 4), f"#{num:02d} ZH 繁中成果", fill=(140, 240, 180), font=ui_font)
                sheet.paste(jp_im, (0, y0 + 24), jp_im)
                sheet.paste(zh_im, (512, y0 + 24), zh_im)
            s_nm = f"preview_{chunk[0][0]:02d}_{chunk[-1][0]:02d}.png"
            sheet.save(os.path.join(PREVIEW_DIR, s_nm))
        print(f"預覽圖已存至：{PREVIEW_DIR}")

    if args.pack:
        pack_into_mods_spr(maps_spec)


if __name__ == "__main__":
    main()
