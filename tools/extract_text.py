# /// script
# requires-python = ">=3.10"
# dependencies = ["opencc"]
# ///
"""
NGB 繁中化：從遊戲檔案擷取要翻譯的文字，產生日／英／中對照表與術語表（CSV），
再用 officecli 組成 Excel 工作簿。

來源：
  - default.xbe 的文字表（.data 0x436240 的 11 類指標表、0x43626C 的筆數；每筆 id／英文指標／日文指標）
  - spr.afs 裡的 messtr.mes（MESSTR，11 群組，每筆 id／類別／英文位移／日文位移）

用法（在專案根目錄）：
  uv run --script NGB_TChinese/tools/extract_text.py            # 產生 CSV 與 xlsx（xlsx 已存在就停止）
  uv run --script NGB_TChinese/tools/extract_text.py --csv-only # 只產生 CSV
  uv run --script NGB_TChinese/tools/extract_text.py --force    # 覆蓋既有 xlsx（會蓋掉已填的翻譯！）

遊戲目錄預設 C:\\XboxGames\\NinjaGaidenBlack，可用環境變數 NGB_GAME_DIR 指定。
"""

import argparse
import csv
import math
import os
import re
import shutil
import struct
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TCH = os.path.join(ROOT, "NGB_TChinese")
OUT_DIR = os.path.join(TCH, "translation")
GAME_DIR = os.environ.get("NGB_GAME_DIR", r"C:\XboxGames\NinjaGaidenBlack")
GAME_FILES = os.path.join(GAME_DIR, "userdata", "game")

XBE_TABLE_PTRS = 0x436240
XBE_TABLE_COUNTS = 0x43626C
XBE_CATEGORIES = 11

XBE_CAT_NAMES = {
    0: "系統訊息與確認", 1: "招式條件", 2: "選項", 3: "商人對話", 4: "Xbox Live",
    5: "系統錯誤", 6: "影片字幕", 7: "古書", 8: "任務模式", 9: "主選單與難度", 10: "街機操作說明",
    11: "武器招式",
}
XBE_TECH_START = 0x436368
XBE_TECH_END = 0x439000
MES_GROUP_NAMES = {
    0: "物品名稱", 1: "物品說明", 2: "魔神文獻", 3: "章節名稱", 4: "章節導言", 5: "提示",
    6: "區域樓層名", 7: "地點名", 8: "曲名", 9: "國家", 10: "秘傳書",
}
# 這幾段原始資料的指標順序是「日文、英文」（和其他類相反）。
# 2026-11-15 實測：日文模式的任務選擇畫面顯示「超忍への道標」＝第 1 個指標。
SWAPPED_RANGES = {
    8: [(0x8000E, 0x8001A),   # 任務群組名稱（超忍への道標…Hurricane Pack）
        (0x8007F, 0x8009C)],  # 任務目標標語（レイチェルを救え！…）
    10: [(0xA0000, 0xAFFFF)],  # 街機操作說明（操作説明、跳べ、LIFE／ENERGY…）
}
SWAP_NOTE = "原始資料英日指標相反：日文模式顯示第 1 個指標，寫回時中文放第 1 個指標"


def is_swapped(cat, id_):
    return any(a <= id_ <= b for a, b in SWAPPED_RANGES.get(cat, []))


JP_SUB_DUMMY = "字幕ダミーデータ"
EN_SUB_DUMMY = "subtitle dummy data"

CTRL_RE = re.compile(r"@B.|@A.|@-?\d+|%\d*[ds]|\{[0-9A-F]{2}\}")


# ---------- 讀檔 ----------

class Xbe:
    def __init__(self, path):
        self.d = open(path, "rb").read()
        base = struct.unpack_from("<I", self.d, 0x104)[0]
        nsec, hdr = struct.unpack_from("<II", self.d, 0x11C)
        self.secs = []
        for i in range(nsec):
            o = hdr - base + i * 56
            _flags, va, vsz, raw, rsz, name_va = struct.unpack_from("<IIIIII", self.d, o)
            no = name_va - base
            self.secs.append((self.d[no:self.d.index(b"\0", no)].decode(), va, vsz, raw, rsz))

    def off(self, va):
        for _n, sva, _vsz, raw, rsz in self.secs:
            if sva <= va < sva + rsz:
                return raw + (va - sva)
        raise ValueError(f"VA {va:#x} 不在 XBE 的檔案內容裡")

    def u32(self, va):
        return struct.unpack_from("<I", self.d, self.off(va))[0]

    def u16(self, va):
        return struct.unpack_from("<H", self.d, self.off(va))[0]

    def raw_cstr(self, va):
        o = self.off(va)
        return self.d[o:self.d.index(b"\0", o)]

    def slot(self, va):
        """原地改寫可用的位元組數：字串本身＋結尾 NUL 之後的補位 0（保留 1 個 NUL）。"""
        o = self.off(va)
        e = self.d.index(b"\0", o)
        z = e
        while z < len(self.d) and self.d[z] == 0:
            z += 1
        return z - o - 1


def read_afs_member(afs_path, name):
    with open(afs_path, "rb") as f:
        d = f.read(8)
        if d[:4] != b"AFS\0":
            raise ValueError(f"{afs_path} 不是 AFS")
        n = struct.unpack_from("<I", d, 4)[0]
        ents = [struct.unpack("<II", f.read(8)) for _ in range(n)]
        doff, _dsz = struct.unpack("<II", f.read(8))
        for i in range(n):
            f.seek(doff + 48 * i)
            nm = f.read(32).rstrip(b"\0").decode("latin-1")
            if nm.lower() == name.lower():
                o, s = ents[i]
                f.seek(o)
                return f.read(s)
    raise KeyError(f"{afs_path} 裡沒有 {name}")


CTL_BYTES = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def dec(b):
    """字串解碼；Excel 不能存的控制字元寫成 {XX}（例如 {01}），寫回時要還原。"""
    try:
        s = b.decode("cp932")
    except UnicodeDecodeError:
        s = b.decode("latin-1")
    return CTL_BYTES.sub(lambda m: "{%02X}" % ord(m.group()), s)


def only_ctl(s):
    return re.fullmatch(r"(\{[0-9A-F]{2}\})+", s) is not None


def parse_mes(d, nlang=2):
    if d[:6] != b"MESSTR":
        raise ValueError("不是 MESSTR")
    _size, ng, _ng2, gtab = struct.unpack_from("<IIII", d, 0xC)
    goffs = struct.unpack_from(f"<{ng}I", d, gtab)
    stride = 4 + 4 * nlang
    groups = []
    for g in goffs:
        n = struct.unpack_from("<I", d, g + 4)[0] // stride
        ents = []
        for i in range(n):
            p = g + i * stride
            id_, kind = struct.unpack_from("<HH", d, p)
            offs = struct.unpack_from(f"<{nlang}I", d, p + 4)
            strs = []
            for o in offs:
                a = g + o
                strs.append(d[a:d.index(b"\0", a)])
            ents.append((id_, kind, strs))
        groups.append(ents)
    return groups


# ---------- 字數 ----------

def jp_width(s):
    """日文欄顯示寬度：全形 1、半形 0.5；按鍵圖示 @Bx 算 1、%d 算 1、@-1 之類算 0。"""
    lines = s.split("\n")
    ws = []
    for ln in lines:
        w = 0.0
        i = 0
        while i < len(ln):
            m = CTRL_RE.match(ln, i)
            if m:
                t = m.group()
                w += 1 if t.startswith(("@B", "@A", "%")) else 0
                i = m.end()
                continue
            c = ln[i]
            w += 0.5 if (ord(c) < 0x80 or 0xFF61 <= ord(c) <= 0xFF9F) else 1
            i += 1
        ws.append(w)
    return ws


def en_width(s):
    return [len(CTRL_RE.sub("#", ln)) for ln in s.split("\n")]


def has_cjk(s):
    return any(ord(c) >= 0x3000 for c in s)


def fmt_num(x):
    return str(int(x)) if float(x).is_integer() else f"{x:.1f}"


# ---------- 組表 ----------

HEADER = ["鍵值", "來源", "類別", "序號", "id", "日文", "英文", "中文", "狀態",
          "中文上限_每行字數", "中文上限_行數",
          "日文_總寬", "日文_最長行寬", "日文_行數", "日文_位元組", "日文_XBE原地上限位元組",
          "英文_字元數", "英文_最長行", "英文_行數", "英文_位元組", "英文_XBE原地上限位元組",
          "控制碼", "備註"]


def make_row(key, src, cat, idx, id_, jp_b, en_b, slot_jp, slot_en, status, note):
    jp, en = dec(jp_b), dec(en_b)
    jw, ew = jp_width(jp), en_width(en)
    if has_cjk(jp):
        lim_line, lim_lines = math.ceil(max(jw)), len(jw)
    else:
        lim_line, lim_lines = math.ceil(max(ew) / 2), len(ew)
        if status == "待譯":
            note = (note + "；" if note else "") + "上限依英文估（英文 2 字元≈中文 1 字）"
    ctrls = sorted(set(CTRL_RE.findall(jp + "\n" + en)))
    return [key, src, cat, idx, id_, jp, en, "", status,
            lim_line if jp or en else "", lim_lines if jp or en else "",
            fmt_num(sum(jw)), fmt_num(max(jw)), len(jw), len(jp_b), slot_jp,
            len(en), max(ew), len(ew), len(en_b), slot_en,
            " ".join(ctrls), note]


def build_xbe_rows(xbe):
    rows, skipped, seen, seen_jpp = [], 0, set(), set()
    for c in range(XBE_CATEGORIES):
        tab = xbe.u32(XBE_TABLE_PTRS + 4 * c)
        n = xbe.u16(XBE_TABLE_COUNTS + 2 * c)
        for i in range(n):
            e = tab + 12 * i
            id_, enp, jpp = xbe.u32(e), xbe.u32(e + 4), xbe.u32(e + 8)
            swapped = is_swapped(c, id_)
            if swapped:                          # 原始資料這幾段的英日指標相反
                enp, jpp = jpp, enp
            seen_jpp.add(jpp)
            en_b, jp_b = xbe.raw_cstr(enp), xbe.raw_cstr(jpp)
            en, jp = dec(en_b), dec(jp_b)
            note = SWAP_NOTE if swapped else ""
            if not en and not jp:
                skipped += 1
                continue
            if en == EN_SUB_DUMMY and jp == JP_SUB_DUMMY:
                skipped += 1
                continue
            if jp == JP_SUB_DUMMY:
                status = "參考"
                note = "英文字幕專用，日文模式不顯示；可當同一段日文字幕的英文對照"
            elif en == EN_SUB_DUMMY:
                status = "待譯"
                note = "日文字幕專用；英文對照見同一段的英文字幕列"
            elif jp == en and not has_cjk(jp):
                status = "日文欄是英文"
                note = (note + "；" if note else "") + "日文模式也顯示英文（選單英文字型）；只改資料無法顯示中文"
            else:
                status = "待譯"
            key = f"XBE-{id_:#07x}"
            if key in seen:                      # 同一類裡偶有重複 id
                key = f"{key}-{i:03d}"
            seen.add(key)
            rows.append(make_row(key, "default.xbe", f"{c} {XBE_CAT_NAMES[c]}", i,
                                 f"{id_:#07x}", jp_b, en_b, xbe.slot(jpp), xbe.slot(enp), status, note))
    return rows, skipped, seen_jpp


def build_tech_rows(xbe, existing_jpp):
    """擷取 default.xbe 武器招式表（VA 0x436368～0x4387c4，每筆 24 bytes，去重後 139 筆＋1 筆共用 XBE-0x2002a）。"""
    rows, seen, idx = [], set(), 0
    va = XBE_TECH_START
    while va < XBE_TECH_END:
        enp = xbe.u32(va + 4)
        jpp = xbe.u32(va + 8)
        if 0x400000 <= enp <= 0x416000 and 0x400000 <= jpp <= 0x416000:
            if jpp not in seen and jpp not in existing_jpp:
                seen.add(jpp)
                en_b, jp_b = xbe.raw_cstr(enp), xbe.raw_cstr(jpp)
                key = f"TECH-{jpp:#08x}"
                rows.append(make_row(key, "default.xbe", f"11 {XBE_CAT_NAMES[11]}", idx,
                                     f"{jpp:#08x}", jp_b, en_b, xbe.slot(jpp), xbe.slot(enp),
                                     "待譯", "武器招式表（fjp_at01）"))
                idx += 1
            va += 24
        else:
            va += 4
    return rows


def build_mes_rows(mes):
    rows, skipped = [], 0
    for g, ents in enumerate(mes):
        seen = {}
        for i, (id_, _kind, (en_b, jp_b)) in enumerate(ents):
            en, jp = dec(en_b), dec(jp_b)
            if (not en or only_ctl(en)) and (not jp or only_ctl(jp)):
                skipped += 1
                continue
            key = f"MES-{g:02d}-{id_:#06x}"
            if key in seen:
                key = f"{key}-{i:03d}"
            seen[key] = 1
            if jp == en and not has_cjk(jp):
                status, note = "日文欄是英文", "日文模式也顯示英文；能否改成中文待確認"
            else:
                status, note = "待譯", ""
            rows.append(make_row(key, "messtr.mes", f"{g} {MES_GROUP_NAMES[g]}", i, f"{id_:#06x}",
                                 jp_b, en_b, "", "", status, note))
    return rows, skipped


# ---------- 術語表 ----------

GLOSSARY_HEADER = ["分類", "日文", "英文", "中文", "狀態", "出處", "備註"]

# 人工整理的核心術語（中文為建議譯名，待確認）
CORE_TERMS = [
    ("人物", "リュウ・ハヤブサ", "Ryu Hayabusa", "龍隼", "主角。中文圈慣用「龍隼」"),
    ("人物", "綾音", "Ayane", "綾音", ""),
    ("人物", "レイチェル", "Rachel", "瑞秋", ""),
    ("人物", "ムライ", "Murai", "村井", "隼之里的長老"),
    ("人物", "ムラマサ", "Muramasa", "村正", "道具店店主"),
    ("人物", "ドク", "Doku", "多庫", "譯名待確認"),
    ("人物", "ガモフ", "Gamov", "加莫夫", "譯名待確認"),
    ("人物", "ヴィゴル皇帝", "Vigoor Emperor", "維格爾皇帝", "譯名待確認"),
    ("地名", "ヴィゴル帝国", "Vigoor Empire", "維格爾帝國", "譯名待確認"),
    ("地名", "タイロン", "Tairon", "泰隆", "譯名待確認"),
    ("地名", "隼の里", "Hayabusa Village", "隼之里", ""),
    ("系統", "忍法", "Ninpo", "忍法", ""),
    ("系統", "絶技", "Ultimate Technique", "絕技", ""),
    ("系統", "エッセンス", "Essence", "魂", "敵人掉落的能量球"),
    ("系統", "カルマ", "Karma", "Karma", "計分"),
    ("系統", "魔神", "Fiend", "魔神", ""),
    ("系統", "龍の一族", "Dragon Lineage", "龍之一族", ""),
    ("系統", "黄金のスカラベ", "Golden Scarab", "黃金聖甲蟲", ""),
    ("系統", "セーブポイント", "Save Point", "存檔點", ""),
    ("武器", "龍剣", "Dragon Sword", "龍劍", ""),
    ("武器", "黒龍丸", "Dark Dragon Blade", "黑龍丸", "日文作「魔刀 黒龍丸」"),
]


def build_glossary(mes):
    import opencc
    jp2t, t2tw = opencc.OpenCC("jp2t"), opencc.OpenCC("t2tw")

    def auto(jp):
        if not jp or any(0x3040 <= ord(c) <= 0x30FF for c in jp):
            return ""
        return t2tw.convert(jp2t.convert(jp))

    rows, seen = [], set()
    for cat, jp, en, zh, note in CORE_TERMS:
        rows.append([cat, jp, en, zh, "建議", "人工整理", note])
        seen.add((jp, en))
    for g, cat in ((0, "物品"), (10, "秘傳書"), (3, "章節"), (7, "地點"), (6, "區域樓層")):
        for id_, _kind, (en_b, jp_b) in mes[g]:
            jp, en = dec(jp_b).replace("\n", " "), dec(en_b).replace("\n", " ")
            if not jp and not en or (jp, en) in seen:
                continue
            seen.add((jp, en))
            zh = auto(jp)
            rows.append([cat, jp, en, zh, "自動轉換（待確認）" if zh else "待譯",
                         f"MES-{g:02d}-{id_:#06x}", ""])
    return rows


# ---------- 輸出 ----------

def write_csv(path, header, rows):
    # 寫 UTF-8 BOM，Excel 才會用 UTF-8 開啟（日文不會變亂碼）
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def merge_existing(path, header, rows, key_cols, keep_cols):
    """CSV 已存在時保留使用者填的欄位（中文等）：同鍵值的列沿用舊值；舊檔獨有的列（使用者自己加的）接在最後。"""
    if not os.path.exists(path):
        return rows, 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        old = list(csv.reader(f))
    if not old or old[0] != header:
        raise SystemExit(f"{path} 的標題列和工具不一致，為免蓋掉你的修改，停止。請先改名或移走這個檔案。")
    ki = [header.index(k) for k in key_cols]
    kp = [header.index(k) for k in keep_cols]
    old_by_key = {tuple(r[i] for i in ki): r for r in old[1:]}
    kept, seen = 0, set()
    out = []
    for r in rows:
        r = [str(v) for v in r]
        k = tuple(r[i] for i in ki)
        seen.add(k)
        o = old_by_key.get(k)
        if o:                                    # 舊檔有這一列：使用者的欄位一律以舊檔為準
            if any(o[i] != r[i] for i in kp):
                kept += 1
            for i in kp:
                r[i] = o[i]
        out.append(r)
    extra = [r for k, r in old_by_key.items() if k not in seen]
    return out + extra, kept


def officecli(*args):
    exe = shutil.which("officecli")
    if not exe:
        raise SystemExit("找不到 officecli，請改用 --csv-only")
    r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise SystemExit(f"officecli {' '.join(args)} 失敗：{r.stdout}{r.stderr}")
    return r.stdout


TEXT_WIDTHS = {"A": 20, "B": 11, "C": 14, "D": 6, "E": 9, "F": 40, "G": 46, "H": 40, "I": 12, "V": 14, "W": 40}
GLOSS_WIDTHS = {"A": 10, "B": 30, "C": 30, "D": 30, "E": 16, "F": 16, "G": 30}


def style_sheet(xlsx, sheet, nrows, ncols, widths, wrap_cols):
    last = chr(ord("A") + ncols - 1)
    officecli("set", xlsx, f"/{sheet}/A1:{last}1", "--prop", "font.bold=true", "--prop", "fill=#DDEBF7")
    for col, w in widths.items():
        officecli("set", xlsx, f"/{sheet}/col[{col}]", "--prop", f"width={w}")
    for col in wrap_cols:
        officecli("set", xlsx, f"/{sheet}/{col}2:{col}{nrows + 1}",
                  "--prop", "alignment.wrapText=true", "--prop", "alignment.vertical=top")


def build_xlsx(xlsx, text_csv, gloss_csv, notes, ntext, ngloss):
    officecli("create", xlsx)
    officecli("set", xlsx, "/Sheet1", "--prop", "name=翻譯稿")
    officecli("add", xlsx, "/", "--type", "sheet", "--prop", "name=術語表")
    officecli("add", xlsx, "/", "--type", "sheet", "--prop", "name=說明")
    officecli("import", xlsx, "/翻譯稿", text_csv, "--header")
    officecli("import", xlsx, "/術語表", gloss_csv, "--header")
    notes_csv = os.path.join(OUT_DIR, "_notes.csv")
    write_csv(notes_csv, ["說明"], [[n] for n in notes])
    officecli("import", xlsx, "/說明", notes_csv)
    os.remove(notes_csv)
    style_sheet(xlsx, "翻譯稿", ntext, len(HEADER), TEXT_WIDTHS, ["F", "G", "H", "W"])
    style_sheet(xlsx, "術語表", ngloss, len(GLOSSARY_HEADER), GLOSS_WIDTHS, [])
    officecli("set", xlsx, "/說明/col[A]", "--prop", "width=120")
    officecli("set", xlsx, "/翻譯稿/H2:H" + str(ntext + 1), "--prop", "fill=#FFF2CC")
    officecli("close", xlsx)


NOTES = [
    "翻譯稿：default.xbe 文字表與 spr.afs/messtr.mes 的全部非空字串，一列一筆。只填「中文」欄，其他欄位不要改。",
    "中文是放進「日文」那一欄（遊戲選 Japanese 時顯示），所以排版以日文為準。",
    "狀態：待譯＝要翻；參考＝英文字幕專用列，日文模式不顯示，只給譯者對照；日文欄是英文＝日文模式也顯示英文，只改資料無法中文化，先不翻；試譯＝試翻內容。",
    "中文上限_每行字數／行數：日文欄是日文時＝日文最長一行的寬度與行數；日文欄是英文時＝英文最長一行 ÷ 2。中文每字算 1 格。",
    "日文寬度：全形字 1、半形字 0.5；按鍵圖示 @BX／@BA 等算 1、%d 算 1、@-1 算 0（排版控制）。",
    "XBE原地上限位元組：不搬動字串、直接原地改寫時可用的位元組數（字串＋後面的補位 0）。中文一字 2 位元組。messtr.mes 會整檔重建，沒有這個限制。",
    "控制碼要原樣保留：\\n 換行、@BX/@BA/@BB/@BY 按鍵圖示、@-1、%d。",
    "字表限制：每個畫面只能用約 256 個不同字（16×16 像素），詳見 NGB_TChinese/README.md。",
    "術語表：人工整理的核心術語為「建議」；其餘由 OpenCC（jp2t＋t2tw）從日文漢字自動轉換，含假名的條目留空待譯。",
    "即時演算過場字幕（.rtm）與圖片內嵌文字暫不翻譯，保留日文。",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv-only", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    xbe_orig = os.path.join(GAME_FILES, "default.xbe.ngb_orig")
    xbe = Xbe(xbe_orig if os.path.exists(xbe_orig) else os.path.join(GAME_FILES, "default.xbe"))
    mes = parse_mes(read_afs_member(os.path.join(GAME_FILES, "spr.afs"), "messtr.mes"))

    xrows, xskip, seen_jpp = build_xbe_rows(xbe)
    mrows, mskip = build_mes_rows(mes)
    trows = build_tech_rows(xbe, seen_jpp)
    rows = xrows + mrows + trows
    text_csv = os.path.join(OUT_DIR, "text_table.csv")
    rows, kept_t = merge_existing(text_csv, HEADER, rows, ["鍵值"], ["中文", "狀態"])
    write_csv(text_csv, HEADER, rows)
    gloss = build_glossary(mes)
    gloss_csv = os.path.join(OUT_DIR, "glossary.csv")
    gloss, kept_g = merge_existing(gloss_csv, GLOSSARY_HEADER, gloss, ["日文", "英文"], ["中文", "狀態", "備註"])
    write_csv(gloss_csv, GLOSSARY_HEADER, gloss)
    print(f"保留既有填寫：翻譯稿 {kept_t} 列、術語表 {kept_g} 列")

    by_status = {}
    for r in rows:
        by_status[r[8]] = by_status.get(r[8], 0) + 1
    print(f"default.xbe：{len(xrows)} 筆（略過空白／雙佔位 {xskip}）＋武器招式 {len(trows)} 筆")
    print(f"messtr.mes：{len(mrows)} 筆（略過空白 {mskip}）")
    print("狀態：", by_status)
    print(f"術語表：{len(gloss)} 筆")
    print("CSV：", text_csv, gloss_csv)

    if a.csv_only:
        return
    xlsx = os.path.join(OUT_DIR, "ngb_zh_tw_translation.xlsx")
    if os.path.exists(xlsx):
        if not a.force:
            print(f"{xlsx} 已存在，不覆蓋（裡面可能有已填的翻譯）。要重建請加 --force。")
            return
        os.remove(xlsx)
    build_xlsx(xlsx, text_csv, gloss_csv, NOTES, len(rows), len(gloss))
    print("xlsx：", xlsx)


if __name__ == "__main__":
    main()
