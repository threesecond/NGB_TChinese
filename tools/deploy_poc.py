# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""
NGB 繁中化 POC 部署：把序章影片字幕（XBE 文字表 0x60064～0x60081 的日文欄）換成翻譯稿的中文試譯。

做法（路線 A，只改資料）：
  1. 字型：用思源黑體重畫 spr.afs 的 fjp_pr01.spr（影片字幕字表），改寫 jpfont.map 第 13 表的字碼清單。
     標點、全形空白沿用共用表 0（cp932 原碼）。能用 cp932 表示的中文字用原碼，其餘借用沒用到的漢字碼位。
  2. 文字：中文依上面的碼位編碼，原地寫進 game\\default.xbe 的日文字串（不搬動、不超過原本空間）。
  3. 字型檔打包成 userdata\\mods\\spr.afs（同大小原地替換子檔）；default.xbe 不經 mods，直接改原檔並先備份。

用法（在專案根目錄，遊戲要先關閉）：
  uv run --script NGB_TChinese/tools/deploy_poc.py            # 部署
  uv run --script NGB_TChinese/tools/deploy_poc.py --dry-run  # 只產生檔案到 NGB_TChinese/build，不動遊戲
  uv run --script NGB_TChinese/tools/deploy_poc.py --restore  # 還原 default.xbe、移除 mods\\spr.afs

測試：遊戲內 OPTIONS → Language → Text and Subtitles = Japanese、Subtitles = On，開新遊戲看序章。
其他影片的日文字幕會因為字表被換掉而顯示錯字，這是 POC 的已知限制。
"""

import argparse
import csv
import os
import shutil
import struct
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TCH = os.path.join(ROOT, "NGB_TChinese")
BUILD = os.path.join(TCH, "build")
FONT = os.path.join(TCH, "_fonts", "NotoSansCJKtc-Bold.otf")
TEXT_CSV = os.path.join(TCH, "translation", "text_table.csv")
GAME_DIR = os.environ.get("NGB_GAME_DIR", r"C:\XboxGames\NinjaGaidenBlack")
GAME_FILES = os.path.join(GAME_DIR, "userdata", "game")
MODS = os.path.join(GAME_DIR, "userdata", "mods")
XBE_PATH = os.path.join(GAME_FILES, "default.xbe")
XBE_BACKUP = XBE_PATH + ".ngb_orig"
SPR_AFS = os.path.join(GAME_FILES, "spr.afs")
MOD_SPR = os.path.join(MODS, "spr.afs")

XBE_TABLE_PTRS, XBE_TABLE_COUNTS = 0x436240, 0x43626C
# jpfont.map 子表：0＝標點／假名／全形英數，1＝fjp_is01（系統用字）。兩張每個畫面都載入，不改。
COMMON_TABLES = (0, 1)
# 要部署的畫面：(字表檔, jpfont.map 子表編號, 翻譯稿鍵值)。字表與子表的對應見 README「字型怎麼運作」。
GROUPS = [
    ("fjp_pr01.spr", 13, [f"XBE-{i:#07x}" for i in range(0x60064, 0x60082)], (0,)),     # 序章影片字幕（只確認過共用表 0）
    ("fjp_op01.spr", 12, [f"XBE-{i:#07x}" for i in range(0x20030, 0x2003C)], (0, 1)),  # 選項說明
    ("fjp_menu.spr", 28, [f"XBE-{i:#07x}" for i in range(0x00032, 0x00037)], (0, 1)),  # 難度說明
    ("fjp_cp01.spr", 5, ["MES-03-0x0000", "MES-03-0x0100", "MES-04-0x0000"], (0, 1)),                    # 第一章章節卡：標題、導言
]
CELL, COLS, CAPACITY = 16, 16, 256


# ---------- XBE ----------

class Xbe:
    def __init__(self, data):
        self.d = bytearray(data)
        base = struct.unpack_from("<I", self.d, 0x104)[0]
        nsec, hdr = struct.unpack_from("<II", self.d, 0x11C)
        self.secs = []
        for i in range(nsec):
            o = hdr - base + i * 56
            _f, va, _vs, raw, rsz, _n = struct.unpack_from("<IIIIII", self.d, o)
            self.secs.append((va, raw, rsz))

    def off(self, va):
        for sva, raw, rsz in self.secs:
            if sva <= va < sva + rsz:
                return raw + va - sva
        raise ValueError(hex(va))

    def u32(self, va):
        return struct.unpack_from("<I", self.d, self.off(va))[0]

    def u16(self, va):
        return struct.unpack_from("<H", self.d, self.off(va))[0]

    def entries(self, cat):
        tab, n = self.u32(XBE_TABLE_PTRS + 4 * cat), self.u16(XBE_TABLE_COUNTS + 2 * cat)
        for i in range(n):
            e = tab + 12 * i
            yield self.u32(e), self.u32(e + 4), self.u32(e + 8)

    def cstr_span(self, va):
        o = self.off(va)
        e = self.d.index(b"\0", o)
        z = e
        while z < len(self.d) and self.d[z] == 0:
            z += 1
        return o, e - o, z - o - 1          # 位移、原長度、可用空間（保留 1 個 NUL）


# ---------- AFS ----------

def afs_members(data):
    n = struct.unpack_from("<I", data, 4)[0]
    ents = [struct.unpack_from("<II", data, 8 + 8 * i) for i in range(n)]
    doff = struct.unpack_from("<I", data, 8 + 8 * n)[0]
    names = [data[doff + 48 * i: doff + 48 * i + 32].rstrip(b"\0").decode("latin-1") for i in range(n)]
    return {nm.lower(): (o, s) for nm, (o, s) in zip(names, ents)}


# ---------- jpfont.map ----------

def map_tables(m):
    base, offs, p = 0x30, [], 0x50
    while True:
        o = struct.unpack_from("<I", m, p)[0]
        if o == 0:
            break
        offs.append(base + o)
        p += 4
    return offs


def table_codes(m, offs, k):
    end = offs[k + 1] if k + 1 < len(offs) else offs[k] + 0x220
    return [struct.unpack_from(">H", m, q)[0] for q in range(offs[k], end, 2)]


# ---------- XPR0 P8 ----------

def swizzle_table(w, h):
    tab = [0] * (w * h)
    for y in range(h):
        for x in range(w):
            o = bit = 0
            xx, yy, mw, mh = x, y, w, h
            while mw > 1 or mh > 1:
                if mw > 1:
                    o |= (xx & 1) << bit; xx >>= 1; mw >>= 1; bit += 1
                if mh > 1:
                    o |= (yy & 1) << bit; yy >>= 1; mh >>= 1; bit += 1
            tab[y * w + x] = o
    return tab


def spr_encode(spr, rgba):
    hdr = struct.unpack_from("<I", spr, 8)[0]
    tex = pal = None
    for o in range(0xC, hdr - 20, 4):
        c = struct.unpack_from("<I", spr, o)[0]
        if (c & 0xFFFF00FF) == 0x00040001 and tex is None:
            data, _l, fmt = struct.unpack_from("<III", spr, o + 4)
            tex = (data, fmt)
        if (c & 0xFFFF00FF) == 0x00830001 and pal is None:
            pal = struct.unpack_from("<I", spr, o + 4)[0]
    data, fmt = tex
    assert (fmt >> 8) & 0xFF == 0x0B, "不是 P8 貼圖"
    w, h = 1 << ((fmt >> 20) & 0xF), 1 << ((fmt >> 24) & 0xF)
    assert rgba.size == (w, h)
    q = rgba.quantize(colors=256, method=Image.Quantize.FASTOCTREE)
    palette = (q.getpalette(rawmode="RGBA") or [])[:1024]
    palette += [0] * (1024 - len(palette))
    out = bytearray(spr)
    sw, idx, base = swizzle_table(w, h), q.load(), hdr + data
    for y in range(h):
        for x in range(w):
            out[base + sw[y * w + x]] = idx[x, y]
    for i in range(256):
        r, g, b, a = palette[i * 4:i * 4 + 4]
        out[hdr + pal + i * 4: hdr + pal + i * 4 + 4] = bytes((b, g, r, a))
    return bytes(out)


def render_sheet(chars):
    # 遊戲取樣每格的第 1～16 列（實測：畫滿 0～15 列時字頂被切、字底多出下一列的頂端）。
    # 照原日文字表的版面：字形＋陰影只放在第 1～15 列、第 0～14 欄，第 0 列與第 15 欄留空。
    top, bottom, right = 1, 15, 14
    aw, ah = right + 1, bottom - top + 1               # 白色字形可用 15×15；陰影超出的部分會被裁掉
    # 全部字用同一個字級：取能讓這批字全部完整放進格子的最大字級（大小一致比較好看）
    for s in (13, 12):                                 # 13px 已實機確認；所有字表用同一字級
        font = ImageFont.truetype(FONT, s)
        if all((lambda bb: bb[2] - bb[0] <= aw and bb[3] - bb[1] <= ah)(font.getbbox(c)) for c in chars):
            break
    print(f"字表字級 {s}px")
    im = Image.new("RGBA", (CELL * COLS, CELL * COLS), (0, 0, 0, 0))
    for i, ch in enumerate(chars):
        l, t, r, b = font.getbbox(ch)
        cell = Image.new("RGBA", (CELL, CELL), (0, 0, 0, 0))
        dr = ImageDraw.Draw(cell)
        x = (aw - (r - l)) // 2 - l
        y = top + (ah - (b - t)) // 2 - t
        dr.text((x + 1, y + 1), ch, font=font, fill=(0, 0, 0, 230))   # 原字表的右下陰影
        dr.text((x, y), ch, font=font, fill=(255, 255, 255, 255))
        px = cell.load()
        for k in range(CELL):                          # 第 0 列與第 15 欄保證透明
            px[k, 0] = (0, 0, 0, 0)
            px[CELL - 1, k] = (0, 0, 0, 0)
        im.alpha_composite(cell, ((i % COLS) * CELL, (i // COLS) * CELL))
    return im


# ---------- 編碼 ----------

def is_hanzi(c):
    return 0x3400 <= ord(c) <= 0x9FFF or 0xF900 <= ord(c) <= 0xFAFF


def cp932(c):
    try:
        b = c.encode("cp932")
        return b if len(b) == 2 else None
    except UnicodeEncodeError:
        return None


def free_codes(used):
    for lead in list(range(0x88, 0xA0)) + list(range(0xE0, 0xEB)):
        for trail in list(range(0x40, 0x7F)) + list(range(0x80, 0xFD)):
            c = (lead << 8) | trail
            if c not in used and cp932(bytes([lead, trail]).decode("cp932", "ignore") or "\0"):
                yield c


def mes_strings(mes):
    """messtr.mes：{鍵值: (日文字串位移, 長度)}，鍵值和 extract_text.py 相同（MES-群組-id）。"""
    _size, ng, _n2, gtab = struct.unpack_from("<IIII", mes, 0xC)
    out = {}
    for g, go in enumerate(struct.unpack_from(f"<{ng}I", mes, gtab)):
        n = struct.unpack_from("<I", mes, go + 4)[0] // 12
        for i in range(n):
            id_, _k, _en, jp = struct.unpack_from("<HHII", mes, go + 12 * i)
            a = go + jp
            key = f"MES-{g:02d}-{id_:#06x}"
            if key in out:
                key = f"{key}-{i:03d}"
            out[key] = (a, mes.index(b"\0", a) - a)
    return out


def build(args):
    if not os.path.exists(XBE_BACKUP) and not args.dry_run:
        shutil.copy2(XBE_PATH, XBE_BACKUP)
    xbe = Xbe(open(XBE_BACKUP if os.path.exists(XBE_BACKUP) else XBE_PATH, "rb").read())
    afs = bytearray(open(SPR_AFS, "rb").read())
    mem = afs_members(afs)
    mo, ms = mem["jpfont.map"]
    jmap = bytearray(afs[mo:mo + ms])
    offs = map_tables(jmap)
    tab_sets = {t: set(table_codes(jmap, offs, t)) | {0x8140} for t in COMMON_TABLES}   # 共用表不改
    common = set().union(*tab_sets.values())
    meo, mes_ = mem["messtr.mes"]
    mes = bytearray(afs[meo:meo + mes_])
    mes_pos = mes_strings(mes)

    with open(TEXT_CSV, encoding="utf-8-sig", newline="") as f:
        zh = {r["鍵值"]: r["中文"] for r in csv.DictReader(f)}
    groups = []
    for sheet_file, table, keys, gtabs in GROUPS:
        lines = {k: zh.get(k, "") for k in keys}
        missing = [k for k, s in lines.items() if not s]
        if missing:
            raise SystemExit(f"翻譯稿缺少中文：{missing}")
        groups.append((sheet_file, table, lines, set().union(*(tab_sets[t] for t in gtabs))))

    # 字 → 碼位。2026-11-15 實測：沿用 cp932 原碼時，若同一碼也出現在別張子表，遊戲可能先查到那張表
    # （字圖沒載入）而顯示空白。所以每個畫面的每個漢字都配一個「所有子表都沒出現過」的碼位，
    # 各畫面各用一組；只有標點、假名、全形英數沿用共用表 0（cp932 原碼）。
    t0 = tab_sets[0]
    for _sf, _t, lines, _gc in groups:
        for s in lines.values():
            for c in s:
                if not is_hanzi(c) and c != "\n" and not c.isascii():
                    b = cp932(c)
                    if not b or struct.unpack(">H", b)[0] not in t0:
                        raise SystemExit(f"標點「{c}」不在共用表 0，POC 不支援")
    taken = set()
    for k in range(len(offs)):
        taken |= set(table_codes(jmap, offs, k))
    pool = free_codes(taken)
    gcode = []                                          # 每個畫面：{字: 碼位}
    for _sf, _t, lines, _gc in groups:
        m = {}
        for s in lines.values():
            for c in s:
                if is_hanzi(c) and c not in m:
                    m[c] = next(pool)
        gcode.append(m)
    hanzi = sorted({c for m in gcode for c in m})
    own = {}

    def enc(s, code):
        out = bytearray()
        for c in s:
            if c == "\n" or c.isascii():
                out += c.encode("ascii")
            elif is_hanzi(c):
                out += struct.pack(">H", code[c])
            else:
                out += cp932(c)
        return bytes(out)

    xbe_jp = {}
    for cat in sorted({int(k[4:], 16) >> 16 for _s, _t, ls, _c in groups for k in ls if k.startswith("XBE-")}):
        for id_, _en, jp in xbe.entries(cat):
            xbe_jp[f"XBE-{id_:#07x}"] = jp

    os.makedirs(BUILD, exist_ok=True)
    report, rows = [], []
    for (sheet_file, table, lines, _gc), code in zip(groups, gcode):
        chars = list(code)
        old_len = len(table_codes(jmap, offs, table))
        if len(chars) > min(CAPACITY, old_len):
            raise SystemExit(f"{sheet_file} 用字 {len(chars)} 超過字表容量 {CAPACITY}")
        for k, cv in enumerate([code[c] for c in chars] + [0x8140] * (old_len - len(chars))):
            struct.pack_into(">H", jmap, offs[table] + 2 * k, cv)
        so, ss = mem[sheet_file]
        sheet = render_sheet(chars)
        afs[so:so + ss] = spr_encode(bytes(afs[so:so + ss]), sheet)
        sheet.save(os.path.join(BUILD, sheet_file.replace(".spr", "_zh.png")))
        tight = 0.0
        for key, s in lines.items():
            b = enc(s, code)
            if key.startswith("XBE-"):
                o, n, room = xbe.cstr_span(xbe_jp[key])
                buf = xbe.d
            else:
                o, n = mes_pos[key]
                room = n                                # messtr.mes 字串緊接著排，只能用原長度
                buf = mes
            if len(b) > room:
                raise SystemExit(f"{key} 中文 {len(b)} 位元組超過原地空間 {room}")
            buf[o:o + n] = b"\0" * n
            buf[o:o + len(b)] = b
            tight = max(tight, len(b) / room)
        report.append(f"{sheet_file}：{len(lines)} 筆，字表用 {len(chars)}/{CAPACITY} 格，最緊一筆用掉原地空間 {tight:.0%}")
        rows += [[c, f"{code[c]:04X}", "專用碼位", sheet_file, chars.index(c)] for c in chars]
    afs[mo:mo + ms] = jmap
    afs[meo:meo + mes_] = mes

    big = os.path.join(os.environ.get("TEMP", BUILD), "ngb_tchinese_poc")   # 大檔不放進 OneDrive 專案
    os.makedirs(big, exist_ok=True)
    open(os.path.join(big, "default.xbe"), "wb").write(xbe.d)
    open(os.path.join(big, "spr.afs"), "wb").write(afs)
    with open(os.path.join(BUILD, "charmap.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["字", "碼位", "來源", "字表", "格號"])
        w.writerows(rows)
    print("\n".join(report))
    print(f"不同漢字 {len(hanzi)}；專用碼位共 {sum(len(m) for m in gcode)} 個（每個畫面各一組，所有子表都沒用過）")
    if args.dry_run:
        print("dry-run：產生在", big, "（字表預覽與字碼對照在", BUILD, "）")
        return
    os.makedirs(MODS, exist_ok=True)
    shutil.copy2(os.path.join(big, "spr.afs"), MOD_SPR)
    shutil.copy2(os.path.join(big, "default.xbe"), XBE_PATH)
    print("已部署：", XBE_PATH, "（原檔備份", XBE_BACKUP, "）、", MOD_SPR)


def restore():
    if os.path.exists(XBE_BACKUP):
        shutil.copy2(XBE_BACKUP, XBE_PATH)
        print("已還原", XBE_PATH)
    if os.path.exists(MOD_SPR):
        os.remove(MOD_SPR)
        print("已移除", MOD_SPR)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--restore", action="store_true")
    a = ap.parse_args()
    if a.restore:
        restore()
    else:
        build(a)


if __name__ == "__main__":
    main()
