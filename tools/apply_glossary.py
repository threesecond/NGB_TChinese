# /// script
# requires-python = ">=3.10"
# ///
"""
NGB 繁中化：把術語表（translation/glossary.csv）的中文帶入翻譯稿，並檢查已填的中文有沒有照術語表。

1. 名稱列（messtr.mes 的物品名稱 0、章節名稱 3、區域樓層名 6、地點名 7、秘傳書 10）本身就是術語表的條目：
   狀態為「待譯／試譯／術語表」的列，中文直接換成術語表的譯名，狀態改成「術語表」。
   其他狀態（使用者自己標的）一律不動。
2. 其他已填中文的列：日文裡出現術語表的詞、中文卻沒有用對應譯名的，列出來給人看（不自動改）。
3. 同步 xlsx（translation/ngb_zh_tw_translation.xlsx，用 officecli）：
   - 翻譯稿工作表：只寫這次有改的列，而且只在 xlsx 的值還等於改之前的 CSV 值時才寫；
     在 Excel 裡另外改過的列會列為衝突、不覆蓋。
   - 術語表工作表：以 glossary.csv 為準整張同步（術語表的正本是 CSV）。
   xlsx 被 Excel 開著（檔案鎖住）時停止，什麼都不寫。

用法（在專案根目錄）：
  uv run --script NGB_TChinese/tools/apply_glossary.py            # 套用並同步 xlsx
  uv run --script NGB_TChinese/tools/apply_glossary.py --dry-run  # 只列出會改什麼
"""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TR = os.path.join(ROOT, "NGB_TChinese", "translation")
TEXT_CSV = os.path.join(TR, "text_table.csv")
GLOSS_CSV = os.path.join(TR, "glossary.csv")
XLSX = os.path.join(TR, "ngb_zh_tw_translation.xlsx")

NAME_GROUPS = {"00", "03", "06", "07", "10"}       # messtr.mes 群組：物品、章節、區域樓層、地點、秘傳書
OVERWRITABLE = {"待譯", "試譯", "術語表"}
STATUS = "術語表"


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f))


def write_csv(path, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)


def flat(s):
    return s.replace("\n", " ").strip()


def glossary_lookup(gloss):
    by_key, by_jpen, by_jp = {}, {}, {}
    for g in gloss:
        if g["出處"].startswith("MES-"):
            by_key[g["出處"]] = g
        by_jpen[(g["日文"], g["英文"].strip())] = g
        by_jp.setdefault(g["日文"], set()).add(g["中文"])

    def find(key, jp, en):
        g = by_key.get(key)
        if g and g["日文"] == jp:
            return g["中文"]
        g = by_jpen.get((jp, en))
        if g:
            return g["中文"]
        zs = by_jp.get(jp, set())
        return next(iter(zs)) if len(zs) == 1 else None
    return find, by_jp


def term_issues(jp, zh, terms):
    """日文裡出現的術語（長詞優先，已比對的位置遮掉，避免「サムライ」誤抓「ムライ」），中文沒有任何一個對應譯名的。"""
    out, s = [], jp
    for tj, zs in terms:
        if tj in s:
            s = s.replace(tj, "\0" * len(tj))
            if not any(z in zh for z in zs):
                out.append((tj, "／".join(sorted(zs))))
    return out


# ---------- xlsx（officecli） ----------

def officecli(*args):
    exe = shutil.which("officecli")
    if not exe:
        raise SystemExit("找不到 officecli")
    r = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        raise SystemExit(f"officecli {' '.join(args[:3])} 失敗：{r.stdout[-800:]}{r.stderr[-800:]}")
    return r.stdout


def xlsx_locked(path):
    try:
        with open(path, "r+b"):
            return False
    except PermissionError:
        return True


def xlsx_grid(sheet, last_col, nrows):
    d = json.loads(officecli("get", XLSX, f"/{sheet}/A1:{last_col}{nrows}", "--json"))
    g = {}
    for c in d["data"]["results"][0]["children"]:
        m = re.match(r".*/([A-Z]+)(\d+)$", c["path"])
        g[(m[1], int(m[2]))] = c.get("text", "")
    return g


def xlsx_batch(cmds):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
        json.dump(cmds, f, ensure_ascii=False)
        tmp = f.name
    try:
        officecli("batch", XLSX, "--input", tmp)
    finally:
        os.remove(tmp)


def col(i):
    return chr(ord("A") + i)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    rows = read_csv(TEXT_CSV)
    hdr = rows[0]
    ki, ji, ei, zi, si = (hdr.index(c) for c in ("鍵值", "日文", "英文", "中文", "狀態"))
    graw = read_csv(GLOSS_CSV)
    gloss = [dict(zip(graw[0], r)) for r in graw[1:]]
    find, by_jp = glossary_lookup(gloss)
    terms = sorted(((j, zs) for j, zs in by_jp.items() if len(j) >= 2 and all(zs)), key=lambda t: -len(t[0]))

    changed, skipped, missing = [], [], []
    for n, r in enumerate(rows[1:], 2):
        key = r[ki]
        if not (key.startswith("MES-") and key[4:6] in NAME_GROUPS):
            continue
        zh = find(key, flat(r[ji]), flat(r[ei]))
        if zh is None:
            missing.append(key)
            continue
        if r[si] not in OVERWRITABLE:
            if r[zi] != zh:
                skipped.append((key, r[si], r[zi], zh))
            continue
        if r[zi] != zh or r[si] != STATUS:
            changed.append((n, key, r[zi], r[si], zh))
            r[zi], r[si] = zh, STATUS

    issues = []
    for r in rows[1:]:
        if r[zi] and r[si] != STATUS:
            for tj, tz in term_issues(r[ji], r[zi], terms):
                issues.append((r[ki], tj, tz, r[zi]))

    print(f"名稱列帶入術語表：{len(changed)} 列有變更")
    for _n, key, old, olds, new in changed:
        if old:
            print(f"  改：{key} 「{old}」（{olds}）→「{new}」")
    if missing:
        print(f"術語表找不到對應的名稱列 {len(missing)} 列：{', '.join(missing)}")
    if skipped:
        print(f"使用者自訂狀態、沒有覆蓋的列 {len(skipped)} 列（中文和術語表不同）：")
        for key, st, old, new in skipped:
            print(f"  {key}（{st}）「{old}」，術語表「{new}」")
    print(f"已填中文但沒照術語表的列：{len(issues)} 處")
    for key, tj, tz, zh in issues:
        print(f"  {key}：日文有「{tj}」→ 術語表「{tz}」，中文：{zh.replace(chr(10), '⏎')}")

    if a.dry_run:
        print("dry-run：沒有寫入任何檔案")
        return
    if os.path.exists(XLSX) and xlsx_locked(XLSX):
        raise SystemExit(f"{XLSX} 被鎖住（Excel 開著？），請先關閉再執行。沒有寫入任何檔案。")

    # 翻譯稿工作表：只寫 xlsx 值還等於舊 CSV 值的列
    cmds, conflicts = [], []
    if os.path.exists(XLSX) and changed:
        xg = xlsx_grid("翻譯稿", col(max(zi, si)), len(rows))
        for n, key, old, olds, new in changed:
            if xg.get(("A", n)) != key or xg.get((col(zi), n), "") != old or xg.get((col(si), n), "") != olds:
                conflicts.append(key)
                continue
            cmds.append({"command": "set", "path": f"/翻譯稿/{col(zi)}{n}", "props": {"value": new, "type": "string"}})
            cmds.append({"command": "set", "path": f"/翻譯稿/{col(si)}{n}", "props": {"value": STATUS, "type": "string"}})
    if conflicts:
        raise SystemExit(f"xlsx 翻譯稿有 {len(conflicts)} 列和 CSV 不一致（可能在 Excel 改過）：{', '.join(conflicts[:20])}。"
                         "請先把 xlsx 與 CSV 對齊，沒有寫入任何檔案。")

    # 術語表工作表：以 glossary.csv 為準
    gcmds = []
    if os.path.exists(XLSX):
        ncol = len(graw[0])
        gg = xlsx_grid("術語表", col(ncol - 1), len(graw) + 50)
        for n, r in enumerate(graw, 1):
            for c in range(ncol):
                v = r[c] if c < len(r) else ""
                if gg.get((col(c), n), "").strip() != v.strip():
                    gcmds.append({"command": "set", "path": f"/術語表/{col(c)}{n}", "props": {"value": v, "type": "string"}})
        extra = [n for (c, n), v in gg.items() if n > len(graw) and v]
        if extra:
            print(f"注意：xlsx 術語表在第 {min(extra)} 列之後還有 CSV 沒有的內容，沒有動它")

    write_csv(TEXT_CSV, rows)
    print("已寫入", TEXT_CSV)
    if cmds or gcmds:
        xlsx_batch(cmds + gcmds)
        officecli("close", XLSX)
        print(f"已同步 xlsx：翻譯稿 {len(cmds) // 2} 列、術語表 {len(gcmds)} 格")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
