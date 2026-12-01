# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""
NGB 繁中化 正式部署：把翻譯稿（translation/text_table.csv）所有已填中文的列部署進遊戲（路線 A，只改資料）。
deploy_poc.py 的後繼版：POC 只處理固定的幾個畫面，這支依「規則」決定每一列用哪張字表，並自動檢查容量。

做法：
  1. 每一列依來源／類別／id 決定「可用字表」（RULES）。字表＝jpfont.map 子表，對應 spr.afs 的 fjp_*.spr。
  2. 中文字若在共用表 0（保留格）或表 1（保留格）有同形字，直接沿用 cp932 原碼；影片字幕只沿用表 0。
  3. 常駐字表擴容（demo.afs/fontjpn.spr 圖 1＝表 0、圖 2＝表 1）：利用經全遊戲掃描確認零使用的安全空槽
     （表 0 共 40 格、表 1 共 35 格，合計 75 格），自動放入無場景表依賴的全域系統訊息與招式條件用字，
     剩餘表 0 空間優先放入影片字幕（fjp_pr01）的跨表高頻字，降低場景表壓力。
  4. 其餘漢字放進可用場景字表，每個字在每張表配一個「所有子表都沒出現過」的專用碼位（2026-11-15 實測規則）。
     同一個字被多個類別用到時，放在它們共同可用的表就只佔一格。
  5. 某張表放不下（> 256 格）時，把在那張表用字最多的類別整類退回日文，並凍結它原本依賴的字表，重新分配，直到全部放得下。
  6. 字串原地寫回 default.xbe（可用空間＝原字串＋補位 0）與 messtr.mes（原長度）。英日指標相反的三段寫第 1 個指標。
  7. 離線驗證：每張改過的表只含專用碼位、每個寫入的字串依當下規則解碼回來和翻譯稿一致。

用法（在專案根目錄，遊戲要先關閉）：
  uv run --script NGB_TChinese/tools/deploy.py               # 部署（含常駐字表擴容 demo.afs）
  uv run --script NGB_TChinese/tools/deploy.py --no-resident # 不修改 demo.afs 常駐字表
  uv run --script NGB_TChinese/tools/deploy.py --dry-run     # 只產生到 %TEMP%\\ngb_tchinese 與 NGB_TChinese/build，不動遊戲
  uv run --script NGB_TChinese/tools/deploy.py --restore     # 還原（含移除 mods\\demo.afs）
報告寫在 NGB_TChinese/build/deploy_report.txt（各字表用量、退回日文的類別、沒寫入的列與原因）。
"""

import argparse
import collections
import csv
import os
import shutil
import struct
import sys

from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import deploy_poc as P  # noqa: E402  共用 XBE／AFS／jpfont.map／P8 編碼與字表繪製

BUILD, TEXT_CSV = P.BUILD, P.TEXT_CSV
DEMO_AFS = os.path.join(P.GAME_FILES, "demo.afs")
MOD_DEMO = os.path.join(P.MODS, "demo.afs")
CAPACITY = 256

# 2026-11-25 全遊戲文字全面繁中化（XBE／MES／TECH／STY／RTM）後確認零使用的常駐安全格：
# 表 0（demo.afs/fontjpn.spr 圖 1，全遊戲含影片字幕與過場字幕常駐，共 188 格）：
#   - 原本全空槽 7 格（249..255，2026-11-20 已實機驗證）
#   - 全遊戲零出現符號／羅馬數字與日文疊字／新字體 19 格（゛゜々―＼±×÷＝％＆※ⅠⅡⅢⅣⅤ＋244「当」、246「遂」）
#   - 全遊戲繁中化後零出現假名 162 格（12「ー」＋73..233 全部平假名與片假名；保留全部標點、全形英數與其餘 6 個共用漢字）
RESIDENT_T0_SLOTS = (
    list(range(249, 256))
    + [9, 10, 11, 12, 13, 16, 27, 28, 29, 30, 31, 33, 36, 234, 235, 236, 237, 238, 244, 246]
    + list(range(73, 234))
)
# 表 1（demo.afs/fontjpn.spr 圖 2，除預錄影片字幕外全畫面常駐，共 65 格）：
#   - 全形小寫 ａ..ｚ 26 格（80..105；XBE VA=0x431058 轉碼表將 ASCII 小寫全轉大寫 Ａ..Ｚ，全遊戲零使用）
#   - 零使用日文漢字 12 格（錬拡肉弾紙閂懐携辿 ＋ 34「会」、232「況」、234「録」）
#   - 全繁中化後零使用日文新字體漢字 27 格（装押戻来続状抜戦剣薬霊図読込扉体撃壊鉄砕捧遥隣横顔対奥）
RESIDENT_T1_SLOTS = (
    list(range(80, 106))
    + [28, 34, 52, 61, 62, 125, 148, 170, 178, 182, 232, 234]
    + [2, 17, 21, 31, 45, 49, 56, 63, 106, 112, 115, 121, 140, 141, 145, 157, 163, 164, 174, 186, 191, 198, 201, 204, 207, 235, 243]
)

# 2026-11-21 實證更正：子表 1 貼圖僅位於 demo.afs/fontjpn.spr（圖 2），spr.afs/fjp_is01.spr 實際是子表 6（古書「創世記…」）
SHEETS = {2: "fjp_at01", 3: "fjp_bk01", 5: "fjp_cp01", 6: "fjp_is01", 7: "fjp_it01", 8: "fjp_it02",
          9: "fjp_if01", 10: "fjp_if02", 11: "fjp_ku01", 12: "fjp_op01", 13: "fjp_pr01", 14: "fjp_rt01",
          15: "fjp_sp01", 16: "fjp_st01", 17: "fjp_st02", 18: "fjp_st03", 19: "fjp_st04", 20: "fjp_st05",
          21: "fjp_st06", 22: "fjp_st07", 23: "fjp_st08", 24: "fjp_st09", 25: "fjp_st10", 26: "fjp_st11",
          27: "fjp_xl01", 28: "fjp_menu"}
# 一定不改的表：0／1 共用（由常駐池個別覆寫安全槽，不整張重建）；4 廢棄表；8 it02（暫停選單未載入）
# 2（at01）、6（is01）、14（rt01，2026-11-25 納入 .rtm 過場字幕）、16～26（st01..st11，納入 .sty 場景互動）均已解凍
NEVER = {0, 1, 4, 8}
DEPLOY_STATUS = {"試譯", "機翻", "術語表", "定稿", "校對"}
SWAPPED = {8: [(0x8000E, 0x8001A), (0x8007F, 0x8009C)], 10: [(0xA0000, 0xAFFFF)]}

# 17 個 *_cmn.afs 對應的場景字表編號（2026-11-24 依原版 jpfont.map 子表 16..26 覆蓋驗證確認）
STY_STAGE_TABLE = {
    "ssato_cmn.afs": 16, "yasik_cmn.afs": 16,
    "zppln_cmn.afs": 17,
    "tln_a_cmn.afs": 18, "tln_b_cmn.afs": 18,
    "chrch_cmn.afs": 19,
    "tomb_cmn.afs":  20,
    "rail_cmn.afs":  21,
    "suiro_cmn.afs": 22,
    "hori_cmn.afs":  23,
    "cave_cmn.afs":  24,
    "pyrmd_cmn.afs": 25,
    "boff_cmn.afs":  26, "tower_cmn.afs": 26, "makai_cmn.afs": 26,
    "hell_cmn.afs":  26, "stdim_cmn.afs": 26,
}
STY_STRING_OPS = {0x82000111, 0x82000112, 0x82000117, 0x8200012B, 0x000000F0}

# 12 個含即時演算過場字幕（.rtm，使用子表 14 fjp_rt01）的 AFS 檔案（其中 demo/boff_cmn/pyrmd_cmn/stdim_cmn 與主流程共用）
RTM_ARCHIVES = (
    "boff_05.afs", "boff_cmn.afs", "demo.afs", "pyrmd_cmn.afs",
    "rtm_chrch.afs", "rtm_makai.afs", "rtm_ssato.afs", "rtm_tlna.afs",
    "rtm_tlnb.afs", "rtm_yasik.afs", "rtm_zppln.afs", "stdim_cmn.afs",
)


# 2026-11-16 實機截圖：暫停選單各分頁載入的字表不同。
#   Weapon／Ninpo 分頁：it01（7）＋if01（9）正常；Item 分頁：it01 正常、if01 的字全部空白（推定 Item 分頁用 if02＝10）。
#   Info 分頁（文書、章節、苦無）：bk01（3）、cp01（5）、it01 正常；苦無（提示）日文缺「室」「車」＝原本這兩字的
#   第一張表被改寫後，查表落到沒載入的表。所以：提示也要翻，並只放在 Info 分頁會載入的表。
#   第二次截圖：Info 分頁放在 at01（2）的字全部空白 → Info 分頁不載入 at01。
#   第三次截圖：放在 ku01（11）的字也空白 → Info 分頁只用 bk01／cp01／it01；文書與提示已改寫成精簡文言以塞進容量。
# 武器、飛行道具、手環、忍法的說明在 Weapon／Ninpo 分頁（if01），其餘物品說明在 Item 分頁（if02）。
WEAPON_TAB_DESC = {0x0001, 0x0026, 0x0044, 0x0098, 0x0095, 0x00c9, 0x00ca, 0x00cb, 0x00e1, 0x00cc, 0x0182, 0x0183,
                   0x00cd, 0x00fa, 0x00ce, 0x00f7, 0x012b, 0x0133, 0x0134,                     # 武器
                   0x0000, 0x0008, 0x0030, 0x008d, 0x008e, 0x0029, 0x002a, 0x00e2, 0x00e3, 0x00f8, 0x0165,  # 飛行道具
                   0x0050, 0x0052, 0x0054, 0x00eb, 0x0055, 0x0166, 0x0167,                     # 手環
                   0x0174, 0x0175, 0x0176, 0x0177, 0x0178, 0x0179, 0x017a,                     # 結い
                   0x009a, 0x009b, 0x009c, 0x000f, 0x009e, 0x009f, 0x00a0, 0x00ac, 0x00ad, 0x00ae}  # 忍法


def rule(src, cat, id_):
    """回傳 (可用字表, 可沿用表 1, 類別名)。可用字表為空＝只用常駐表 0／表 1（含擴容安全槽）。"""
    if src == "TECH":
        # 武器招式表（技表左欄）：載入 it01 + at01，優先沿用 it01 既有字，新字放 at01
        return (2, 7), True, "武器招式"
    if src == "XBE":
        if cat == 0:
            if 0x30 <= id_ <= 0x36:
                return (28,), True, "主選單說明／難度說明"
            if id_ in (0x12, 0x17, 0x18):                       # 商店共用（缺錢／歡迎／再來）：全商店分頁皆常駐 it01
                return (7,), True, "商店共用訊息"
            if 0x13 <= id_ <= 0x16:                             # 商店 SHOP 分頁（2026-11-21 log 確認載入 it01+if02）
                return (10, 7), True, "商店購買訊息"
            if 0x19 <= id_ <= 0x1F:                             # 商店 BLACKSMITH 分頁（2026-11-21 log 確認載入 it01+if01）
                return (9, 7), True, "商店鍛冶訊息"
            if id_ in (0x01, 0x23):
                return (12,), True, "選項確認"
            if 0x24 <= id_ <= 0x2E:                             # 讀檔／存檔畫面已實機確認載入 cp01
                return (5,), True, "存讀檔訊息"
            if id_ in (0x02, 0x03, 0x08, 0x0A, 0x0B):          # 裝備確認：Weapon 分頁（共用 it01，新字優先放 if01）
                return (9, 7), True, "道具選單訊息"
            if 0x04 <= id_ <= 0x11:                             # 使用、回復、強化：Item 分頁（共用 it01，新字優先放 if02）
                return (10, 7), True, "道具選單訊息"
            if 0x4B <= id_ <= 0x52:
                return (7,), True, "道具選單分頁名"
            return (), True, "系統訊息（常駐表）"
        if cat == 2 and id_ == 0x2002A:                         # 「風驅」：與武器招式表共用位址 0x40ce44，走常駐表確保選項與技表皆顯示
            return (), True, "選項／招式共用"
        if cat == 5 and id_ == 0x50003:
            return (12,), True, "選項確認"
        if cat == 5 and id_ in (0x50002, 0x50004):              # Xbox 硬碟空間與 DLC 錯誤（PC 版幾乎不觸發，改配 xl01 釋放常駐表）
            return (27,), True, "Xbox Live／儲存錯誤"
        if cat == 8:
            if 0x8000E <= id_ <= 0x8001A:                       # 任務群組名同時出現在任務選單（menu）與進關標題卡（cp01），走常駐表
                return (), True, "任務群組名稱（常駐表）"
            if 0x8007F <= id_ <= 0x8009C:                       # 任務目標標語顯示於進關標題卡（原版全收於 cp01）
                return (5,), True, "任務目標標語"
            return (28,), True, "任務模式"
        # 招式條件（cat 1）：fjp_at01 已解凍，技表同時載入 at01 + it01，釋放常駐表給任務群組名
        return {1: ((2, 7), True, "招式條件"), 2: ((12,), True, "選項"), 3: ((15,), True, "商人對話"),
                4: ((27,), True, "Xbox Live"), 5: ((), True, "系統錯誤（常駐表）"),
                6: ((13,), False, "影片字幕"), 7: ((6,), True, "古書"),
                10: ((28,), True, "街機操作說明")}.get(cat, (None, True, f"XBE 類別 {cat}"))
    if cat == 1:
        # Weapon／Ninpo 分頁載入 it01+if01，Item 分頁載入 it01+if02；優先沿用 it01 既有字，新字放 if01／if02
        return ((9, 7), True, "武器忍法說明") if id_ in WEAPON_TAB_DESC else ((10, 7), True, "物品說明")
    # 2026-11-25 實機確認：劇情／場內觸發的苦無（MES-05）與捲軸文書（MES-02）未開暫停選單，不載入 it01，須獨立只用 ku01（11）／bk01（3）
    return {0: ((7,), True, "物品名稱"), 2: ((3,), True, "魔神文獻／秘傳書內文"),
            3: ((5,), True, "章節名稱"), 4: ((5,), True, "章節導言"), 5: ((11,), True, "提示"),
            6: ((7,), True, "區域樓層名"), 7: ((5,), True, "地點名"), 10: ((7,), True, "秘傳書")}.get(
        cat, (None, True, f"MES 群組 {cat}"))


def code_of(c):
    b = P.cp932(c)
    return struct.unpack(">H", b)[0] if b else None


def load_game():
    xbe = P.Xbe(open(P.XBE_BACKUP if os.path.exists(P.XBE_BACKUP) else P.XBE_PATH, "rb").read())
    afs = bytearray(open(P.SPR_AFS, "rb").read())
    mem = P.afs_members(afs)
    mo, ms = mem["jpfont.map"]
    jmap = bytearray(afs[mo:mo + ms])
    offs = P.map_tables(jmap)
    meo, mes_ = mem["messtr.mes"]
    mes = bytearray(afs[meo:meo + mes_])
    return xbe, afs, mem, jmap, offs, mes


def xbe_targets(xbe):
    """鍵值（同 extract_text.py）→ 中文要寫入的字串 VA。"""
    out = {}
    for cat in range(11):
        seen = set()
        for i, (id_, enp, jpp) in enumerate(xbe.entries(cat)):
            sw = any(a <= id_ <= b for a, b in SWAPPED.get(cat, []))
            key = f"XBE-{id_:#07x}"
            if key in seen:
                key = f"{key}-{i:03d}"
            seen.add(key)
            out[key] = (cat, id_, enp if sw else jpp)
    return out


def patch_fontjpn(spr, slot_chars_by_tex):
    """同大小原地改寫 demo.afs/fontjpn.spr 的指定貼圖（0＝表 0，1＝表 1）安全格，不動其他格子。"""
    hdr = struct.unpack_from("<I", spr, 8)[0]
    texs, pals = [], []
    for o in range(0xC, hdr - 20, 4):
        c = struct.unpack_from("<I", spr, o)[0]
        if (c & 0xFFFF00FF) == 0x00040001:
            data, _l, fmt = struct.unpack_from("<III", spr, o + 4)
            texs.append((data, fmt))
        if (c & 0xFFFF00FF) == 0x00830001:
            pals.append(struct.unpack_from("<I", spr, o + 4)[0])
    assert len(texs) >= 2 and len(pals) >= 2, f"fontjpn.spr 貼圖數異常：{len(texs)}/{len(pals)}"

    font = ImageFont.truetype(P.FONT, 13)
    top, bottom, right = 1, 15, 14
    aw, ah = right + 1, bottom - top + 1
    out = bytearray(spr)
    images = {}

    for ti, slot_chars in slot_chars_by_tex.items():
        if not slot_chars:
            continue
        data, fmt = texs[ti]
        pal = pals[ti]
        assert (fmt >> 8) & 0xFF == 0x0B, f"fontjpn.spr tex[{ti}] 不是 P8 貼圖"
        w, h = 1 << ((fmt >> 20) & 0xF), 1 << ((fmt >> 24) & 0xF)
        assert (w, h) == (256, 256)
        sw = P.swizzle_table(w, h)
        pbytes = spr[hdr + pal:hdr + pal + 1024]
        pix = spr[hdr + data:hdr + data + w * h]
        im = Image.new("RGBA", (w, h))
        px = im.load()
        for y in range(h):
            for x in range(w):
                idx = pix[sw[y * w + x]]
                b, g, r, a = pbytes[idx * 4:idx * 4 + 4]
                px[x, y] = (r, g, b, a)
        for slot_idx, ch in slot_chars:
            l, t, r, b = font.getbbox(ch)
            cell = Image.new("RGBA", (P.CELL, P.CELL), (0, 0, 0, 0))
            dr = ImageDraw.Draw(cell)
            x = (aw - (r - l)) // 2 - l
            y = top + (ah - (b - t)) // 2 - t
            dr.text((x + 1, y + 1), ch, font=font, fill=(0, 0, 0, 230))
            dr.text((x, y), ch, font=font, fill=(255, 255, 255, 255))
            cpx = cell.load()
            for k in range(P.CELL):
                cpx[k, 0] = (0, 0, 0, 0)
                cpx[P.CELL - 1, k] = (0, 0, 0, 0)
            ox, oy = (slot_idx % P.COLS) * P.CELL, (slot_idx // P.COLS) * P.CELL
            im.paste(cell, (ox, oy))
        q = im.quantize(colors=256, method=Image.Quantize.FASTOCTREE)
        palette = (q.getpalette(rawmode="RGBA") or [])[:1024]
        palette += [0] * (1024 - len(palette))
        qpx, base = q.load(), hdr + data
        for y in range(h):
            for x in range(w):
                out[base + sw[y * w + x]] = qpx[x, y]
        for i in range(256):
            r, g, b, a = palette[i * 4:i * 4 + 4]
            out[hdr + pal + i * 4:hdr + pal + i * 4 + 4] = bytes((b, g, r, a))
        images[ti] = im

    assert len(out) == len(spr)
    return bytes(out), images


def patch_cpstart(spr, titles_16):
    """同大小原地重繪 spr.afs/cpstart.spr 的日文版 16 章大字標題貼圖（tex 12..14 P8＋tex 15..17 A8 發光遮罩）。"""
    assert len(titles_16) == 16
    hdr = struct.unpack_from("<I", spr, 8)[0]
    res = []
    for pos in range(0xC, hdr - 20, 4):
        c = struct.unpack_from("<I", spr, pos)[0]
        if (c & 0xFFFF00FF) == 0x00040001:
            data, _l, fmt = struct.unpack_from("<III", spr, pos + 4)
            w, h = 1 << ((fmt >> 20) & 0xF), 1 << ((fmt >> 24) & 0xF)
            ti = sum(1 for r in res if r[0] == "TEX")
            res.append(("TEX", ti, data, (fmt >> 8) & 0xFF, w, h))
        elif (c & 0xFFFF00FF) == 0x00830001:
            pal = struct.unpack_from("<I", spr, pos + 4)[0]
            res.append(("PAL", pal))

    def render_cell(text, cell_w, cell_h=32):
        label = f"\u201c{text}\u201d"
        sz = 24
        font = ImageFont.truetype(P.FONT, sz)
        l, t, r, b = font.getbbox(label)
        while (r - l) > cell_w - 14 and sz > 14:
            sz -= 1
            font = ImageFont.truetype(P.FONT, sz)
            l, t, r, b = font.getbbox(label)
        tw, th = r - l, b - t
        # 繪製金屬白灰漸層字形＋黑陰影，貼近原版章節標題質感
        mask = Image.new("L", (cell_w, cell_h), 0)
        x = (cell_w - tw) // 2 - l
        y = (cell_h - th) // 2 - t - 1
        ImageDraw.Draw(mask).text((x, y), label, font=font, fill=255)
        grad = Image.new("RGBA", (cell_w, cell_h), (0, 0, 0, 0))
        gpx = grad.load()
        for yy in range(cell_h):
            k = yy / max(1, cell_h - 1)
            v = int(255 - 95 * k)          # 上白 (255) 下銀灰 (160)
            for xx in range(cell_w):
                a = mask.getpixel((xx, yy))
                if a:
                    gpx[xx, yy] = (v, v, min(255, v + 6), a)
        cell = Image.new("RGBA", (cell_w, cell_h), (0, 0, 0, 0))
        ImageDraw.Draw(cell).text((x + 2, y + 2), label, font=font, fill=(0, 0, 0, 235))
        cell.alpha_composite(grad)
        glow = mask.filter(ImageFilter.GaussianBlur(radius=2.2))
        glow = glow.point(lambda p: min(255, int(p * 1.35)))
        return cell, glow

    # 原圖實測格中心：tex12(1024x128) 3欄(中心171/511/851)×4列(1..12章)；tex13(1024x32) 3欄(13..15章)；tex14(256x32) 1欄(16章)
    layouts = {
        12: (1024, 128, [(c, r, 1 + c * 340, r * 32, 340, titles_16[c * 4 + r]) for c in range(3) for r in range(4)]),
        13: (1024, 32,  [(c, 0, 1 + c * 340, 0,      340, titles_16[12 + c])     for c in range(3)]),
        14: (256,  32,  [(0, 0, 0,           0,      256, titles_16[15])]),
    }
    rendered = {}
    for ti, (w, h, cells) in layouts.items():
        rgba = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        glow = Image.new("L", (w, h), 0)
        for _c, _r, x0, y0, cw, title in cells:
            ci, gi = render_cell(title, cw, 32)
            rgba.paste(ci, (x0, y0))
            glow.paste(gi, (x0, y0))
        rendered[ti] = rgba
        rendered[ti + 3] = glow  # tex 15/16/17 為對應的 A8 柔焦發光遮罩

    out = bytearray(spr)
    for idx, item in enumerate(res):
        if item[0] != "TEX" or item[1] not in rendered:
            continue
        _, ti, data, fmt, w, h = item
        sw = P.swizzle_table(w, h)
        base = hdr + data
        if fmt == 0x0B:
            pal = next(r[1] for r in res[idx + 1:] if r[0] == "PAL")
            q = rendered[ti].quantize(colors=256, method=Image.Quantize.FASTOCTREE)
            palette = (q.getpalette(rawmode="RGBA") or [])[:1024]
            palette += [0] * (1024 - len(palette))
            qpx = q.load()
            for y in range(h):
                for x in range(w):
                    out[base + sw[y * w + x]] = qpx[x, y]
            for i in range(256):
                r_, g_, b_, a_ = palette[i * 4:i * 4 + 4]
                out[hdr + pal + i * 4:hdr + pal + i * 4 + 4] = bytes((b_, g_, r_, a_))
        elif fmt == 0x19:
            gpx = rendered[ti].load()
            for y in range(h):
                for x in range(w):
                    out[base + sw[y * w + x]] = gpx[x, y]
        else:
            raise AssertionError(f"cpstart.spr tex[{ti}] 未預期格式 {fmt:#x}")
    assert len(out) == len(spr)
    return bytes(out), {12: rendered[12], 13: rendered[13], 14: rendered[14]}


def parse_sty_blocks(blob):
    """解析 stry_dat (.sty) 內所有 16-byte 對齊的文字區塊（支援 6 語 5 個 0x0C、尾端多 1 個 0x0C、ref 雙語 1 個 0x0C、以及 ref 無 0x0C），回傳 [(start, end, parts, jp), ...]。"""
    if not blob.startswith(b"stry_dat"):
        return []
    base = struct.unpack_from("<I", blob, 0x20)[0]
    n = len(blob)
    ref_addrs = set()
    ref_addrs_strict = set()
    for off4 in range(base, n - 8, 4):
        op = struct.unpack_from("<I", blob, off4)[0]
        if op in STY_STRING_OPS:
            v = struct.unpack_from("<I", blob, off4 + 4)[0]
            abs_t = base + v
            if base <= abs_t < n and abs_t % 16 == 0:
                ref_addrs.add(abs_t)
                if op != 0x000000F0:
                    ref_addrs_strict.add(abs_t)

    def valid_multi(blk, p):
        cnt = blk.count(b"\x0c")
        if cnt not in (1, 5, 6):
            return None
        if cnt == 1 and p not in ref_addrs_strict:
            return None
        parts = blk.split(b"\x0c")
        if cnt == 6 and parts[6] != b"":
            return None
        if any(b < 0x09 or (0x0E <= b < 0x20) for b in parts[1]):
            return None
        try:
            jp = parts[0].decode("cp932")
        except Exception:
            return None
        if any(ord(c) < 0x20 and c not in "\n\r\t" for c in jp):
            return None
        return parts, jp

    results = []
    covered = []
    pos = base
    last_end = base
    while True:
        ff = blob.find(b"\x0c", pos)
        if ff == -1:
            break
        end = blob.find(b"\x00", ff, min(n, ff + 8192))
        if end == -1:
            pos = ff + 1
            continue
        prev0 = blob.rfind(b"\x00", last_end, ff)
        lo = last_end if prev0 == -1 else prev0 + 1
        lo_aligned = ((lo + 15) // 16) * 16
        while lo_aligned + 16 <= ff and all(b in (0x00, 0x90) for b in blob[lo_aligned:lo_aligned + 16]):
            lo_aligned += 16
        chosen = None
        parsed = None
        if lo_aligned in ref_addrs:
            parsed = valid_multi(blob[lo_aligned:end], lo_aligned)
            if parsed is not None:
                chosen = lo_aligned
        if chosen is None:
            for p in range(lo_aligned, ff + 1, 16):
                if p in ref_addrs:
                    parsed = valid_multi(blob[p:end], p)
                    if parsed is not None:
                        chosen = p
                        break
        if chosen is None and lo_aligned <= ff:
            parsed = valid_multi(blob[lo_aligned:end], lo_aligned)
            if parsed is not None:
                chosen = lo_aligned
        if chosen is not None:
            parts, jp = parsed
            results.append((chosen, end, parts, jp))
            covered.append((chosen, end))
            last_end = end + 1
            pos = end + 1
            continue
        pos = ff + 1

    # 補充掃描被 STY_STRING_OPS（不含 0xF0）直接指向但遺漏 0x0C 分隔符的文字區塊（例如 tln_a 的「本日貸切」）
    for addr in sorted(ref_addrs_strict):
        if any(s <= addr <= e for s, e in covered):
            continue
        end = blob.find(b"\x00", addr, min(n, addr + 8192))
        if end <= addr:
            continue
        blk = blob[addr:end]
        if b"\x0c" in blk:
            continue
        try:
            jp = blk.decode("cp932")
        except Exception:
            continue
        if any(ord(c) < 0x20 and c not in "\n\r\t" for c in jp):
            continue
        results.append((addr, end, [blk], jp))
    results.sort(key=lambda r: r[0])
    return results


def parse_rtm_events(blob):
    """解析 rtm_dat (.rtm) 區段 1 所有字幕事件（opcode=0x21, mask=0x1F, scale=1.0），回傳 (s1, [(ev_off, ltag, is_jp, a, e), ...])。"""
    if not blob.startswith(b"rtm_dat"):
        return 0, []
    nsec = struct.unpack_from("<I", blob, 0x10)[0]
    if nsec < 2:
        return 0, []
    s1 = struct.unpack_from("<I", blob, 0x24)[0]
    s2 = struct.unpack_from("<I", blob, 0x28)[0] if nsec >= 3 else len(blob)
    if s2 <= s1 or s2 > len(blob):
        s2 = len(blob)
    evs = []
    p = s1
    while True:
        p = blob.find(b"\x21\x00\x00\x00\x1f\x00\x00\x00", p, s2 - 32)
        if p == -1:
            break
        if p % 4 == 0:
            rel, sx, sy, is_jp = struct.unpack_from("<IffI", blob, p + 8)
            if abs(sx - 1.0) < 0.01 and abs(sy - 1.0) < 0.01 and 0 < rel < s2 - s1:
                ltag = struct.unpack_from("<H", blob, p - 14)[0] if p >= 14 else 0
                a = s1 + rel
                e = blob.find(b"\x00", a, min(s2, a + 400))
                if e != -1 and e > a:
                    evs.append((p, ltag, is_jp, a, e))
        p += 4
    return s1, evs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--restore", action="store_true")
    ap.add_argument("--no-resident", action="store_true", help="停用 demo.afs 常駐字表（表 0／表 1）擴容")
    a = ap.parse_args()
    if a.restore:
        P.restore()
        if os.path.exists(MOD_DEMO):
            os.remove(MOD_DEMO)
            print("已移除", MOD_DEMO)
        for afs_nm in sorted(set(STY_STAGE_TABLE) | set(RTM_ARCHIVES) - {"demo.afs"}):
            mp = os.path.join(P.MODS, afs_nm)
            if os.path.exists(mp):
                os.remove(mp)
                print("已移除", mp)
        return

    use_resident = not a.no_resident
    xbe, afs, mem, jmap, offs, mes = load_game()
    ntab = len(offs)
    orig_lists = [P.table_codes(jmap, offs, k) for k in range(ntab)]
    orig = [set(cs) - {0, 0x8140} for cs in orig_lists]
    taken = set().union(*orig)

    # 若啟用常駐擴容，保留格集合須扣除即將覆寫的舊碼，避免任何中文誤沿用被覆寫格
    t0_over = {orig_lists[0][i] for i in RESIDENT_T0_SLOTS} - {0, 0x8140} if use_resident else set()
    t1_over = {orig_lists[1][i] for i in RESIDENT_T1_SLOTS} - {0, 0x8140} if use_resident else set()
    t0 = (orig[0] - t0_over) | {0x8140}
    t1 = orig[1] - t1_over
    xt = xbe_targets(xbe)
    mpos = P.mes_strings(mes)

    with open(TEXT_CSV, encoding="utf-8-sig", newline="") as f:
        all_rows = list(csv.DictReader(f))

    items, skipped = [], []
    sty_map = {}  # orig_jp -> (key, zh, is_mobj)
    rtm_map = {}  # orig_jp -> (key, zh)
    for r in all_rows:
        zh = r["中文"]
        key = r["鍵值"]
        if not zh or r["狀態"] not in DEPLOY_STATUS:
            continue
        if key.startswith("STY-"):
            bad = [c for c in zh if not P.is_hanzi(c) and c not in "\n" and not c.isascii() and code_of(c) not in t0]
            if bad:
                raise SystemExit(f"{key} 有共用表 0 沒有的符號：{''.join(sorted(set(bad)))}")
            sty_map[r["日文"]] = (key, zh, r["類別"] == "場景任務目標")
            continue
        if key.startswith("RTM-"):
            bad = [c for c in zh if not P.is_hanzi(c) and c not in "\n" and not c.isascii() and code_of(c) not in t0]
            if bad:
                raise SystemExit(f"{key} 有共用表 0 沒有的符號：{''.join(sorted(set(bad)))}")
            rtm_map[r["日文"]] = (key, zh)
            continue
        if key.startswith("XBE-"):
            cat, id_, va = xt[key]
            tabs, use1, cname = rule("XBE", cat, id_)
        elif key.startswith("TECH-"):
            tabs, use1, cname = rule("TECH", 11, int(key[5:], 16))
        elif key.startswith("RAWX-"):
            va = int(key[5:], 16)
            if va in (0x40fd5c, 0x40fe14, 0x410aa8):
                tabs, use1, cname = (27,), True, "Xbox Live（表外硬編碼）"
            else:
                tabs, use1, cname = (), True, "系統／操作提示（表外硬編碼）"
        else:
            g = int(key[4:6])
            tabs, use1, cname = rule("MES", g, int(key[7:13], 16))
        if tabs is None:
            skipped.append((key, cname, "此類別不部署"))
            continue
        items.append({"key": key, "zh": zh, "jp": r["日文"], "tabs": tuple(tabs), "use1": use1, "cat": cname})

    def reusable(c, use1):
        k = code_of(c)
        return k is not None and (k in t0 or (use1 and k in t1))

    for it in items:
        bad = [c for c in it["zh"] if not P.is_hanzi(c) and c not in "\n" and not c.isascii() and code_of(c) not in t0]
        if bad:
            raise SystemExit(f"{it['key']} 有共用表 0 沒有的符號：{''.join(sorted(set(bad)))}")
        it["need"] = {c for c in it["zh"] if P.is_hanzi(c) and not reusable(c, it["use1"])}

    # 自動規劃常駐字表（表 0：185 格、表 1：65 格，合計 250 格）
    res_t0_pairs = []   # [(slot_idx, ch), ...]
    res_t1_pairs = []   # [(slot_idx, ch), ...]
    res_t0_set, res_t1_set = set(), set()
    if use_resident:
        must_res = set()
        pr01_need = set()
        cp01_need = set()
        rt01_need = set()
        char_groups = collections.defaultdict(set)
        for it in items:
            if not it["tabs"]:
                must_res |= it["need"]
            if not it["use1"]:
                pr01_need |= it["need"]
            if 5 in it["tabs"]:
                cp01_need |= it["need"]
            for c in it["need"]:
                char_groups[c].add((it["tabs"], it["use1"]))
        # 併入 RTM 過場字幕（fjp_rt01）與 STY 場景互動用字計頻，確保 rt01 充裕不超 256 格並同步緩解各表壓力
        for _jp, (_rk, rzh) in rtm_map.items():
            for c in rzh:
                if P.is_hanzi(c) and not reusable(c, True):
                    rt01_need.add(c)
                    char_groups[c].add(((14,), True))
        for _jp, (_sk, szh, is_mobj) in sty_map.items():
            for c in szh:
                if P.is_hanzi(c) and not reusable(c, True):
                    char_groups[c].add(((5 if is_mobj else 16,), True))
        # 絕不覆寫任何已在保留表 0／表 1 存在的同形字
        assert all(not reusable(c, True) for c in must_res)

        rank = lambda cs: sorted(
            cs,
            key=lambda c: (
                -(1 if c in rt01_need else 0),
                -(1 if c in cp01_need else 0),
                -len(char_groups[c]),
                c,
            ),
        )
        # 表 0（全遊戲含影片字幕與過場常駐）：先放必放常駐字與 pr01 交集，再放 rt01 與 pr01／跨表高頻字
        t0_chars = rank(must_res & pr01_need)
        rem_must = [c for c in rank(must_res - set(t0_chars))]
        need_t0_extra = max(0, len(rem_must) - len(RESIDENT_T1_SLOTS))
        t0_chars += rem_must[:need_t0_extra]
        rem_must = rem_must[need_t0_extra:]
        assert len(t0_chars) <= len(RESIDENT_T0_SLOTS), f"必放常駐字超過容量：{len(t0_chars)} > {len(RESIDENT_T0_SLOTS)}"
        # 優先讓 rt01_need 高頻字進入常駐表（保證 rt01 剩餘 <= 220 格）
        rt_priority = [c for c in rank(rt01_need - set(t0_chars) - set(rem_must)) if not reusable(c, True)]
        rt_take = max(0, len(rt01_need) - 210)
        t0_chars += rt_priority[:min(rt_take, len(RESIDENT_T0_SLOTS) - len(t0_chars))]
        pr01_fill = [c for c in rank(pr01_need - set(t0_chars) - set(rem_must)) if not reusable(c, True)]
        t0_chars += pr01_fill[:len(RESIDENT_T0_SLOTS) - len(t0_chars)]
        if len(t0_chars) < len(RESIDENT_T0_SLOTS):
            other_fill = [c for c in rank(set(char_groups) - set(t0_chars) - set(rem_must)) if not reusable(c, True)]
            t0_chars += other_fill[:len(RESIDENT_T0_SLOTS) - len(t0_chars)]

        # 表 1（除預錄影片字幕外全畫面常駐）：先放其餘必放常駐字，剩餘空位放跨表高頻字（含 rt01／cp01）
        t1_chars = list(rem_must)
        assert len(t1_chars) <= len(RESIDENT_T1_SLOTS), f"表 1 必放字超過容量：{len(t1_chars)} > {len(RESIDENT_T1_SLOTS)}"
        if len(t1_chars) < len(RESIDENT_T1_SLOTS):
            t1_fill = [c for c in rank(set(char_groups) - set(t0_chars) - set(t1_chars)) if not reusable(c, True)]
            t1_chars += t1_fill[:len(RESIDENT_T1_SLOTS) - len(t1_chars)]

        res_t0_pairs = list(zip(RESIDENT_T0_SLOTS, t0_chars))
        res_t1_pairs = list(zip(RESIDENT_T1_SLOTS, t1_chars))
        res_t0_set = set(t0_chars)
        res_t1_set = set(t1_chars)
        assert must_res <= (res_t0_set | res_t1_set)
        for it in items:
            it["need"] -= res_t0_set
            if it["use1"]:
                it["need"] -= res_t1_set

    # categories' Japanese table dependencies (any table that its Japanese rows draw from besides 0/1)
    cat_dep = collections.defaultdict(set)
    for it in items:
        for k in it["tabs"]:
            cat_dep[it["cat"]].add(k)

    excluded = {}            # cat -> reason
    frozen = set(NEVER)
    while True:
        active = [it for it in items if it["cat"] not in excluded]
        # rows whose screen is unknown: OK only if no chars need a dedicated table
        alloc = {k: {} for k in range(ntab)}
        demand = collections.defaultdict(lambda: collections.defaultdict(set))   # table -> cat -> chars
        unplaceable = []
        # most constrained first
        for it in sorted(active, key=lambda x: len(x["tabs"])):
            if not it["need"]:
                continue
            opts = [k for k in it["tabs"] if k not in frozen]
            if not opts:
                unplaceable.append(it)
                continue
            for c in sorted(it["need"]):
                if any(c in alloc[k] for k in opts):
                    k = next(k for k in opts if c in alloc[k])
                else:
                    # 依規則列出的順序優先（例如物品名稱先放 it01），放滿才換下一張
                    k = next((t for t in opts if len(alloc[t]) < CAPACITY), min(opts, key=lambda t: len(alloc[t])))
                    alloc[k][c] = None
                demand[k][it["cat"]].add(c)
        over = [k for k in alloc if len(alloc[k]) > CAPACITY]
        if not over:
            break
        k = max(over, key=lambda t: len(alloc[t]) - CAPACITY)
        worst = max(demand[k], key=lambda c: len(demand[k][c]))
        excluded[worst] = f"字表 {SHEETS.get(k, k)} 需要 {len(alloc[k])} 格，超過 {CAPACITY}（此類別佔 {len(demand[k][worst])} 字）"
        frozen |= cat_dep[worst]

    # rows that cannot be deployed individually (unknown screen and need dedicated chars, or all tables frozen)
    unplaceable_keys = {it["key"] for it in unplaceable}
    active = [it for it in active if it["key"] not in unplaceable_keys]
    for it in unplaceable:
        skipped.append((it["key"], it["cat"], "畫面字表未定或已凍結，且用到共用表沒有的字：" + "".join(sorted(it["need"]))[:30]))
    for it in items:
        if it["cat"] in excluded:
            skipped.append((it["key"], it["cat"], "類別退回日文：" + excluded[it["cat"]]))

    # 掃描 17 個 *_cmn.afs 內的 .sty 場景互動文字並依關卡字表（T16..T26；任務目標沿用 T5 cp01）配置新字
    sty_archives = {}   # afs_nm -> (bytearray, [(sty_nm, o, s, blocks), ...])
    sty_used_keys = set()
    if sty_map:
        for afs_nm, stage_tid in sorted(STY_STAGE_TABLE.items()):
            afs_path = os.path.join(P.GAME_FILES, afs_nm)
            if not os.path.exists(afs_path):
                continue
            abuf = bytearray(open(afs_path, "rb").read())
            amem = P.afs_members(abuf)
            sty_list = []
            for m_nm, (mo_, ms_) in sorted(amem.items()):
                if not m_nm.endswith(".sty"):
                    continue
                blks = parse_sty_blocks(bytes(abuf[mo_:mo_ + ms_]))
                matched = []
                for start, end, parts, jp in blks:
                    if jp in sty_map:
                        skey, szh, is_mobj = sty_map[jp]
                        tid = 5 if is_mobj else stage_tid
                        if tid in frozen:
                            continue
                        need_c = {c for c in szh if P.is_hanzi(c) and not reusable(c, True)
                                  and c not in res_t0_set and c not in res_t1_set}
                        cat_lbl = "場景任務目標" if is_mobj else f"場景互動（{SHEETS[tid]}）"
                        for c in sorted(need_c):
                            if c not in alloc[tid]:
                                alloc[tid][c] = None
                            demand[tid][cat_lbl].add(c)
                        matched.append((start, end, parts, skey, szh, tid))
                        sty_used_keys.add(skey)
                if matched:
                    sty_list.append((m_nm, mo_, ms_, matched))
            if sty_list:
                sty_archives[afs_nm] = (abuf, sty_list)

    # 掃描 12 個 AFS 內的 .rtm 即時演算過場字幕並配置到子表 14（fjp_rt01）
    rtm_plan = {}       # afs_nm -> [(rtm_nm, o, s, s1, evs), ...]
    rtm_used_keys = set()
    if rtm_map and 14 not in frozen:
        for afs_nm in RTM_ARCHIVES:
            afs_path = os.path.join(P.GAME_FILES, afs_nm)
            if not os.path.exists(afs_path):
                continue
            abuf_ro = sty_archives[afs_nm][0] if afs_nm in sty_archives else open(afs_path, "rb").read()
            amem = P.afs_members(abuf_ro)
            rlist = []
            for m_nm, (mo_, ms_) in sorted(amem.items()):
                if not m_nm.endswith(".rtm"):
                    continue
                blob = bytes(abuf_ro[mo_:mo_ + ms_])
                s1, evs = parse_rtm_events(blob)
                jp_hits = []
                for ev_off, ltag, is_jp, orig_a, orig_e in evs:
                    if is_jp != 1:
                        continue
                    jp = blob[orig_a:orig_e].decode("cp932")
                    if jp in rtm_map:
                        rkey, rzh = rtm_map[jp]
                        need_c = {c for c in rzh if P.is_hanzi(c) and not reusable(c, True)
                                  and c not in res_t0_set and c not in res_t1_set}
                        for c in sorted(need_c):
                            if c not in alloc[14]:
                                alloc[14][c] = None
                            demand[14]["過場字幕"].add(c)
                        jp_hits.append((ev_off, orig_a, orig_e, rkey, rzh))
                        rtm_used_keys.add(rkey)
                if jp_hits:
                    rlist.append((m_nm, mo_, ms_, s1, evs, jp_hits))
            if rlist:
                rtm_plan[afs_nm] = rlist

    for k in range(ntab):
        if len(alloc[k]) > CAPACITY:
            raise SystemExit(f"字表 {SHEETS.get(k, k)}（子表 {k}）超容：{len(alloc[k])}/{CAPACITY}")

    # assign codes: unique across everything
    pool = P.free_codes(taken)
    tabcode = {}
    res_t0_code = {ch: next(pool) for _idx, ch in res_t0_pairs}
    res_t1_code = {ch: next(pool) for _idx, ch in res_t1_pairs}
    for k in sorted(alloc):
        for c in alloc[k]:
            tabcode[(k, c)] = next(pool)
    used_tables = sorted(k for k in alloc if alloc[k])
    assert not (set(used_tables) & frozen), (used_tables, frozen)

    def enc_str(zh, tabs, use1, key_lbl):
        out = bytearray()
        for c in zh:
            if c == "\n" or c.isascii():
                out += c.encode("ascii")
            elif c in res_t0_code:
                out += struct.pack(">H", res_t0_code[c])
            elif use1 and c in res_t1_code:
                out += struct.pack(">H", res_t1_code[c])
            elif P.is_hanzi(c) and not reusable(c, use1):
                k = next(k for k in tabs if (k, c) in tabcode)
                out += struct.pack(">H", tabcode[(k, c)])
            else:
                b = P.cp932(c)
                cv = struct.unpack(">H", b)[0]
                assert cv in t0 or (use1 and cv in t1), f"{key_lbl} 沿用字 {c} ({cv:#06x}) 落在被覆寫槽！"
                out += b
        return bytes(out)

    def enc(it):
        return enc_str(it["zh"], it["tabs"], it["use1"], it["key"])

    # 原地改寫 17 個 *_cmn.afs 內的 .sty 六語區塊（完全保留每個區塊與檔案大小）
    sty_patched_occ = 0
    sty_verify_recs = []
    for afs_nm, (abuf, sty_list) in sorted(sty_archives.items()):
        for m_nm, mo_, ms_, matched in sty_list:
            sbuf = bytearray(abuf[mo_:mo_ + ms_])
            for start, end, parts, skey, szh, tid in matched:
                zb = enc_str(szh, (tid,), True, skey)
                blen = end - start
                n0c = len(parts) - 1
                if n0c == 0:
                    # 原版遺漏 0x0C 分隔符、日英連寫的區塊（如 tln_a「本日貸切」）：補入 0x0C 保留英文並讓日文模式只顯示中文
                    en_idx = parts[0].find(b"The sign says")
                    if en_idx != -1 and len(zb) + 1 + (len(parts[0]) - en_idx) <= blen:
                        en_tail = parts[0][en_idx:]
                        nblk = zb + b"\x0c" + en_tail + b"\x00" * (blen - len(zb) - 1 - len(en_tail))
                    else:
                        assert len(zb) <= blen, f"{afs_nm}/{m_nm} {skey} 中文 {len(zb)}B 超過空間 {blen}B"
                        nblk = zb + b"\x00" * (blen - len(zb))
                    assert len(nblk) == blen
                else:
                    rest = b"\x0c" + b"\x0c".join(parts[1:])
                    if len(zb) + len(rest) <= blen:
                        nblk = zb + rest + b"\x00" * (blen - len(zb) - len(rest))
                    else:
                        assert len(zb) + n0c <= blen, f"{afs_nm}/{m_nm} {skey} 中文 {len(zb)}B 超過多語總空間 {blen}B"
                        en_room = blen - len(zb) - n0c
                        en_keep = parts[1][:en_room]
                        nblk = zb + b"\x0c" + en_keep + b"\x0c" * (n0c - 1)
                        nblk += b"\x00" * (blen - len(nblk))
                    assert len(nblk) == blen and nblk.count(b"\x0c") == n0c
                sbuf[start:end] = nblk
                sty_patched_occ += 1
                sty_verify_recs.append((afs_nm, m_nm, mo_ + start, mo_ + start + len(zb), skey, szh))
            assert len(sbuf) == ms_
            abuf[mo_:mo_ + ms_] = sbuf

    # write strings (detect shared-pointer conflicts)
    written = {}
    report_tight = []
    conflicts = []
    for it in active:
        b = enc(it)
        key = it["key"]
        if key.startswith("XBE-"):
            _cat, _id, va = xt[key]
            o, n, room = xbe.cstr_span(va)
            buf, tag = xbe.d, ("X", o)
        elif key.startswith(("TECH-", "RAWX-")):
            va = int(key[5:], 16)
            o, n, room = xbe.cstr_span(va)
            buf, tag = xbe.d, ("X", o)
        else:
            o, n = mpos[key]
            room, buf, tag = n, mes, ("M", o)
        if tag in written and written[tag][1] != b:
            conflicts.append((key, written[tag][0]))
            continue
        if len(b) > room:
            skipped.append((key, it["cat"], f"中文 {len(b)} 位元組超過原地空間 {room}"))
            continue
        if tag not in written:
            buf[o:o + n] = b"\0" * n
            buf[o:o + len(b)] = b
        written[tag] = (key, b)
        report_tight.append(len(b) / room if room else 0)
    for k1, k2 in conflicts:
        skipped.append((k1, "", f"和 {k2} 共用同一個字串但編碼不同，沿用 {k2} 的內容"))

    # rewrite tables + sheets
    os.makedirs(BUILD, exist_ok=True)
    charmap = []
    demo_out = None
    if use_resident and (res_t0_pairs or res_t1_pairs):
        for slot_idx, ch in res_t0_pairs:
            struct.pack_into(">H", jmap, offs[0] + 2 * slot_idx, res_t0_code[ch])
            charmap.append([ch, f"{res_t0_code[ch]:04X}", "fontjpn.spr(tab0)", slot_idx])
        for slot_idx, ch in res_t1_pairs:
            struct.pack_into(">H", jmap, offs[1] + 2 * slot_idx, res_t1_code[ch])
            charmap.append([ch, f"{res_t1_code[ch]:04X}", "fontjpn.spr(tab1)", slot_idx])
        demo_out = bytearray(open(DEMO_AFS, "rb").read())
        dmem = P.afs_members(demo_out)
        assert dmem["cmn.mot"][0] == 0x151000, f"demo.afs cmn.mot 位移異常：{dmem['cmn.mot'][0]:#x}"
        fo, fs = dmem["fontjpn.spr"]
        new_fjp, fjp_imgs = patch_fontjpn(bytes(demo_out[fo:fo + fs]), {0: res_t0_pairs, 1: res_t1_pairs})
        demo_out[fo:fo + fs] = new_fjp
        if 0 in fjp_imgs:
            fjp_imgs[0].save(os.path.join(BUILD, "fontjpn_tab0_zh.png"))
        if 1 in fjp_imgs:
            fjp_imgs[1].save(os.path.join(BUILD, "fontjpn_tab1_zh.png"))
    for k in used_tables:
        chars = list(alloc[k])
        old_len = len(P.table_codes(jmap, offs, k))
        if len(chars) > min(CAPACITY, old_len):
            raise SystemExit(f"table {k} overflow")
        # 只寫入前 256 個字形槽，嚴格保留每張子表尾端 32 bytes 的 0x0000 終止符（避免查表溢位至下一張子表）
        codes = [tabcode[(k, c)] for c in chars] + [0x8140] * (CAPACITY - len(chars))
        for i, cv in enumerate(codes):
            struct.pack_into(">H", jmap, offs[k] + 2 * i, cv)
        name = SHEETS[k] + ".spr"
        so, ss = mem[name]
        sheet = P.render_sheet(chars)
        afs[so:so + ss] = P.spr_encode(bytes(afs[so:so + ss]), sheet)
        if k == 26 and "fjp_st11_l.spr" in mem:
            lo_l, ls_l = mem["fjp_st11_l.spr"]
            afs[lo_l:lo_l + ls_l] = P.spr_encode(bytes(afs[lo_l:lo_l + ls_l]), sheet)
        sheet.save(os.path.join(BUILD, SHEETS[k] + "_zh.png"))
        charmap += [[c, f"{tabcode[(k, c)]:04X}", name, i] for i, c in enumerate(chars)]
    mo, ms = mem["jpfont.map"]
    afs[mo:mo + ms] = jmap
    meo, mes_ = mem["messtr.mes"]
    afs[meo:meo + mes_] = mes
    # 同步重繪 cpstart.spr 的 16 章開章大字標題貼圖（依翻譯稿 MES-03-0x0100..0x010f）
    ch_map = {r["鍵值"]: r["中文"] for r in all_rows if r["鍵值"].startswith("MES-03-0x010") and r["中文"]}
    ch_titles = [ch_map.get(f"MES-03-{0x100 + i:#06x}", "") for i in range(16)]
    if all(ch_titles):
        co, cs = mem["cpstart.spr"]
        new_cp, cp_imgs = patch_cpstart(bytes(afs[co:co + cs]), ch_titles)
        afs[co:co + cs] = new_cp
        cp_imgs[12].save(os.path.join(BUILD, "cpstart_ch1_12_zh.png"))
        cp_imgs[13].save(os.path.join(BUILD, "cpstart_ch13_15_zh.png"))
        cp_imgs[14].save(os.path.join(BUILD, "cpstart_ch16_zh.png"))
    # 若已產出繁中地圖 PNG（images/zh/maps/*.png，由 build_maps.py 建置），一併壓回日文地圖子檔
    zh_maps_dir = os.path.join(P.TCH, "images", "zh", "maps")
    zh_maps_packed = 0
    if os.path.isdir(zh_maps_dir):
        for fn in sorted(os.listdir(zh_maps_dir)):
            if not fn.lower().endswith(".png") or "_" not in fn:
                continue
            spr_nm = fn.split("_", 1)[1][:-4].lower() + ".spr"
            if spr_nm in mem:
                mo_m, ms_m = mem[spr_nm]
                im_m = Image.open(os.path.join(zh_maps_dir, fn)).convert("RGBA")
                afs[mo_m:mo_m + ms_m] = P.spr_encode(bytes(afs[mo_m:mo_m + ms_m]), im_m)
                zh_maps_packed += 1
    # 若已產出繁中介面圖 PNG（images/zh/ui/*.png，如 violence.png → violence.spr），一併壓回 spr.afs
    zh_ui_dir = os.path.join(P.TCH, "images", "zh", "ui")
    zh_ui_packed = []
    if os.path.isdir(zh_ui_dir):
        for fn in sorted(os.listdir(zh_ui_dir)):
            if not fn.lower().endswith(".png"):
                continue
            spr_nm = fn[:-4].lower() + ".spr"
            if spr_nm in mem:
                mo_u, ms_u = mem[spr_nm]
                im_u = Image.open(os.path.join(zh_ui_dir, fn)).convert("RGBA")
                afs[mo_u:mo_u + ms_u] = P.spr_encode(bytes(afs[mo_u:mo_u + ms_u]), im_u)
                zh_ui_packed.append(spr_nm)

    # verify: every subtable keeps its trailing 0x0000 terminator; every dedicated code appears in exactly one table
    newtabs = [P.table_codes(jmap, offs, k) for k in range(ntab)]
    for k, tab in enumerate(newtabs):
        assert tab[-16:] == [0] * 16, f"jpfont.map 子表 {k} 尾端 0x0000 終止符遭覆寫！"
    cnt = collections.Counter(c for k in range(ntab) for c in set(newtabs[k]) - {0, 0x8140})
    for (k, c), cv in tabcode.items():
        assert cnt[cv] == 1, (k, c, hex(cv))
    for ch, cv in res_t0_code.items():
        assert cnt[cv] == 1, ("tab0", ch, hex(cv))
    for ch, cv in res_t1_code.items():
        assert cnt[cv] == 1, ("tab1", ch, hex(cv))
    rev = {cv: c for (k, c), cv in tabcode.items()}
    rev.update({cv: c for c, cv in res_t0_code.items()})
    rev.update({cv: c for c, cv in res_t1_code.items()})
    for tag, (key, b) in written.items():
        s, i = "", 0
        while i < len(b):
            if b[i] < 0x80:
                s += chr(b[i]); i += 1
            else:
                cv = (b[i] << 8) | b[i + 1]
                s += rev.get(cv) or bytes(b[i:i + 2]).decode("cp932")
                i += 2
        zh = next(it["zh"] for it in active if it["key"] == key)
        assert s == zh, (key, s, zh)

    # 離線還原驗證所有 *_cmn.afs 內寫入的 .sty 場景互動字串
    for afs_nm, m_nm, a_start, a_end, skey, szh in sty_verify_recs:
        abuf = sty_archives[afs_nm][0]
        b = bytes(abuf[a_start:a_end])
        assert abuf[a_end] in (0x0C, 0x00), f"{afs_nm}/{m_nm} {skey} 結尾不是 0x0C/0x00"
        s, i = "", 0
        while i < len(b):
            if b[i] < 0x80:
                s += chr(b[i]); i += 1
            else:
                cv = (b[i] << 8) | b[i + 1]
                s += rev.get(cv) or bytes(b[i:i + 2]).decode("cp932")
                i += 2
        assert s == szh, (afs_nm, m_nm, skey, s, szh)

    # 原地改寫 12 個 AFS 內的 .rtm 即時過場字幕（同長度原地寫入；較長者重定位至同檔歐語空位，保持 .rtm 與 .afs 大小完全不變）
    rtm_only_archives = {}  # 非 demo / 非 sty_archives 的 8 個獨立 AFS
    rtm_patched_occ = 0
    rtm_reloc_occ = 0
    rtm_verify_recs = []
    for afs_nm, rlist in sorted(rtm_plan.items()):
        if afs_nm == "demo.afs":
            if demo_out is None:
                demo_out = bytearray(open(DEMO_AFS, "rb").read())
            abuf = demo_out
        elif afs_nm in sty_archives:
            abuf = sty_archives[afs_nm][0]
        else:
            abuf = bytearray(open(os.path.join(P.GAME_FILES, afs_nm), "rb").read())
            rtm_only_archives[afs_nm] = abuf
        for m_nm, mo_, ms_, s1, evs, jp_hits in rlist:
            rbuf = bytearray(abuf[mo_:mo_ + ms_])
            # 蒐集可安全借用的 FR/DE/IT/ES 歐語字串區間（絕不碰 EN 0x13 與任何 JP 字串）
            keep_addrs = {ev[3] for ev in evs if ev[2] == 1 or ev[1] == 0x13}
            euro_raw = sorted({(ev[3], ev[4] + 1) for ev in evs if ev[1] in (0x14, 0x15, 0x16, 0x17) and ev[3] not in keep_addrs})
            euro_free = []
            for ea, ee in euro_raw:
                if euro_free and ea <= euro_free[-1][1]:
                    euro_free[-1][1] = max(euro_free[-1][1], ee)
                else:
                    euro_free.append([ea, ee])

            def alloc_euro(need_len):
                for seg in euro_free:
                    if seg[1] - seg[0] >= need_len:
                        addr = seg[0]
                        seg[0] += need_len
                        return addr
                raise SystemExit(f"{afs_nm}/{m_nm} 歐語字串池空間不足，無法配置 {need_len}B")

            placed_by_orig_a = {}
            for ev_off, orig_a, orig_e, rkey, rzh in jp_hits:
                zb = enc_str(rzh, (14,), True, rkey)
                if orig_a in placed_by_orig_a:
                    new_a, prev_zb = placed_by_orig_a[orig_a]
                    assert prev_zb == zb
                elif len(zb) <= orig_e - orig_a:
                    rbuf[orig_a:orig_e] = zb + b"\x00" * ((orig_e - orig_a) - len(zb))
                    new_a = orig_a
                    placed_by_orig_a[orig_a] = (new_a, zb)
                else:
                    new_a = alloc_euro(len(zb) + 1)
                    rbuf[new_a:new_a + len(zb) + 1] = zb + b"\x00"
                    placed_by_orig_a[orig_a] = (new_a, zb)
                    rtm_reloc_occ += 1
                if new_a != orig_a:
                    struct.pack_into("<I", rbuf, ev_off + 8, new_a - s1)
                rtm_patched_occ += 1
                rtm_verify_recs.append((afs_nm, m_nm, mo_, s1, ev_off, rkey, rzh))
            assert len(rbuf) == ms_
            abuf[mo_:mo_ + ms_] = rbuf
        if afs_nm == "demo.afs":
            assert P.afs_members(abuf)["cmn.mot"][0] == 0x151000

    # 離線還原驗證所有 12 個 AFS 內寫入的 .rtm 過場字幕（依實際指標讀回並解碼）
    for afs_nm, m_nm, mo_, s1, ev_off, rkey, rzh in rtm_verify_recs:
        abuf = demo_out if afs_nm == "demo.afs" else (sty_archives[afs_nm][0] if afs_nm in sty_archives else rtm_only_archives[afs_nm])
        rel = struct.unpack_from("<I", abuf, mo_ + ev_off + 8)[0]
        abs_a = mo_ + s1 + rel
        abs_e = abuf.index(b"\x00", abs_a)
        b = bytes(abuf[abs_a:abs_e])
        s, i = "", 0
        while i < len(b):
            if b[i] < 0x80:
                s += chr(b[i]); i += 1
            else:
                cv = (b[i] << 8) | b[i + 1]
                s += rev.get(cv) or bytes(b[i:i + 2]).decode("cp932")
                i += 2
        assert s == rzh, (afs_nm, m_nm, rkey, s, rzh)

    big = os.path.join(os.environ.get("TEMP", BUILD), "ngb_tchinese")
    os.makedirs(big, exist_ok=True)
    open(os.path.join(big, "default.xbe"), "wb").write(xbe.d)
    open(os.path.join(big, "spr.afs"), "wb").write(afs)
    if demo_out is not None:
        open(os.path.join(big, "demo.afs"), "wb").write(demo_out)
    for afs_nm, (abuf, _sty_list) in sorted(sty_archives.items()):
        open(os.path.join(big, afs_nm), "wb").write(abuf)
    for afs_nm, abuf in sorted(rtm_only_archives.items()):
        open(os.path.join(big, afs_nm), "wb").write(abuf)
    with open(os.path.join(BUILD, "charmap.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["字", "碼位", "字表", "格號"])
        w.writerows(charmap)

    lines = ["NGB 繁中化部署報告" + ("（含常駐字表擴容）" if use_resident else "（停用常駐字表擴容）"), ""]
    lines.append(f"寫入字串 {len(written)} 筆（翻譯稿可部署 {len(items)} 筆）；最緊一筆用掉原地空間 {max(report_tight or [0]):.0%}")
    if sty_archives:
        lines.append(f"場景互動（.sty）：{len(sty_archives)} 個 *_cmn.afs、不重複 {len(sty_used_keys)}/{len(sty_map)} 筆、共寫入 {sty_patched_occ} 處（已全數離線解碼驗證）")
    if rtm_plan:
        lines.append(f"即時過場字幕（.rtm）：{len(rtm_plan)} 個 AFS（{sum(len(v) for v in rtm_plan.values())} 檔）、不重複 {len(rtm_used_keys)}/{len(rtm_map)} 筆、共寫入 {rtm_patched_occ} 處（歐語池重定位 {rtm_reloc_occ} 處，已全數離線解碼驗證）")
    if zh_maps_packed or zh_ui_packed:
        ui_txt = "、".join(zh_ui_packed) if zh_ui_packed else "無"
        lines.append(f"圖片貼圖封裝（spr.afs）：繁中地圖 {zh_maps_packed} 張；繁中介面圖 {len(zh_ui_packed)} 張（{ui_txt}）")
    if use_resident:
        lines.append(f"常駐字表（demo.afs/fontjpn.spr）：")
        lines.append(f"  表 0（全遊戲含影片與過場字幕）：{len(res_t0_pairs)}/{len(RESIDENT_T0_SLOTS)} 格　{''.join(ch for _, ch in res_t0_pairs)}")
        lines.append(f"  表 1（除預錄影片字幕外常駐）：{len(res_t1_pairs)}/{len(RESIDENT_T1_SLOTS)} 格　{''.join(ch for _, ch in res_t1_pairs)}")
    lines.append("場景字表用量：")
    for k in used_tables:
        cats = sorted({cat for cat in demand[k]})
        lines.append(f"  {SHEETS[k]}（子表 {k}）：{len(alloc[k])}/{CAPACITY}　{', '.join(cats)}")
    lines.append("退回日文的類別：" + ("無" if not excluded else ""))
    for cat, why in excluded.items():
        lines.append(f"  {cat}：{why}")
    by = collections.defaultdict(list)
    for key, cat, why in skipped:
        by[why if not why.startswith("類別退回") else "類別退回日文"].append(key)
    lines.append(f"沒有寫入的列：{len(skipped)}")
    for why, keys in by.items():
        lines.append(f"  [{len(keys)}] {why}：{', '.join(keys[:12])}{' …' if len(keys) > 12 else ''}")
    rep = "\n".join(lines)
    open(os.path.join(BUILD, "deploy_report.txt"), "w", encoding="utf-8").write(rep + "\n")
    print(rep)
    if a.dry_run:
        print("dry-run：產生在", big)
        return
    if not os.path.exists(P.XBE_BACKUP):
        shutil.copy2(P.XBE_PATH, P.XBE_BACKUP)
    os.makedirs(P.MODS, exist_ok=True)
    shutil.copy2(os.path.join(big, "spr.afs"), P.MOD_SPR)
    shutil.copy2(os.path.join(big, "default.xbe"), P.XBE_PATH)
    deployed_sty = 0
    for afs_nm in sorted(sty_archives):
        shutil.copy2(os.path.join(big, afs_nm), os.path.join(P.MODS, afs_nm))
        deployed_sty += 1
    deployed_rtm = 0
    for afs_nm in sorted(rtm_only_archives):
        shutil.copy2(os.path.join(big, afs_nm), os.path.join(P.MODS, afs_nm))
        deployed_rtm += 1
    if demo_out is not None:
        shutil.copy2(os.path.join(big, "demo.afs"), MOD_DEMO)
        print(f"已部署：{P.XBE_PATH}（原檔備份 {P.XBE_BACKUP}）、{P.MOD_SPR}、{MOD_DEMO}，以及 {deployed_sty} 個 *_cmn.afs 與 {deployed_rtm} 個 rtm AFS")
    else:
        if os.path.exists(MOD_DEMO):
            os.remove(MOD_DEMO)
            print("已移除舊的", MOD_DEMO)
        print(f"已部署：{P.XBE_PATH}（原檔備份 {P.XBE_BACKUP}）、{P.MOD_SPR}，以及 {deployed_sty} 個 *_cmn.afs 與 {deployed_rtm} 個 rtm AFS")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
