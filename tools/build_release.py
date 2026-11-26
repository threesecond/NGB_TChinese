# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""
NGB 繁體中文化 社群發布包打包工具（純差異補丁格式 NGBP v1）。

原理：
  比對原始美版零售光碟檔案（userdata\\game\\default.xbe.ngb_orig 與 27 個 *.afs）
  與繁體中文化部署成品（userdata\\game\\default.xbe 與 userdata\\mods\\*.afs，或 --rebuild 經 deploy.py --dry-run 產生），
  為每個檔案產生僅含異動位元組的 NGBP v1 + gzip 差異補丁（不含任何原版遊戲資料或 XBE 程式碼），
  自驗逐位元組還原 SHA-256 完全一致後，與安裝／還原腳本、授權與社群 README 打包成 ZIP 放進 NGB_TChinese/release/。

用法（在專案根目錄）：
  uv run --script NGB_TChinese/tools/build_release.py                 # 使用目前已部署的遊戲目錄成品打包
  uv run --script NGB_TChinese/tools/build_release.py --rebuild       # 先執行 deploy.py --dry-run 再打包
  uv run --script NGB_TChinese/tools/build_release.py --version 1.0   # 指定版本號
"""

import argparse
import datetime
import gzip
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TCH = os.path.join(ROOT, "NGB_TChinese")
KIT_DIR = os.path.join(TCH, "release_kit")
RELEASE_DIR = os.path.join(TCH, "release")
DEPLOY_SCRIPT = os.path.join(TCH, "tools", "deploy.py")

GAME_DIR = os.environ.get("NGB_GAME_DIR", r"C:\XboxGames\NinjaGaidenBlack")
GAME_FILES = os.path.join(GAME_DIR, "userdata", "game")
MODS_DIR = os.path.join(GAME_DIR, "userdata", "mods")

# 全部 28 個受繁中化影響的檔案（1 個 default.xbe + 27 個 mods\*.afs）
TARGETS = [
    ("default.xbe", "game"),
    ("spr.afs", "mods"),
    ("demo.afs", "mods"),
    # 17 個關卡 *_cmn.afs（.sty 場景互動＋部分 .rtm）
    ("boff_cmn.afs", "mods"),
    ("cave_cmn.afs", "mods"),
    ("chrch_cmn.afs", "mods"),
    ("hell_cmn.afs", "mods"),
    ("hori_cmn.afs", "mods"),
    ("makai_cmn.afs", "mods"),
    ("pyrmd_cmn.afs", "mods"),
    ("rail_cmn.afs", "mods"),
    ("ssato_cmn.afs", "mods"),
    ("stdim_cmn.afs", "mods"),
    ("suiro_cmn.afs", "mods"),
    ("tln_a_cmn.afs", "mods"),
    ("tln_b_cmn.afs", "mods"),
    ("tomb_cmn.afs", "mods"),
    ("tower_cmn.afs", "mods"),
    ("yasik_cmn.afs", "mods"),
    ("zppln_cmn.afs", "mods"),
    # 8 個獨立過場 AFS（.rtm）
    ("boff_05.afs", "mods"),
    ("rtm_chrch.afs", "mods"),
    ("rtm_makai.afs", "mods"),
    ("rtm_ssato.afs", "mods"),
    ("rtm_tlna.afs", "mods"),
    ("rtm_tlnb.afs", "mods"),
    ("rtm_yasik.afs", "mods"),
    ("rtm_zppln.afs", "mods"),
]

NGBP_MAGIC = b"NGBP"
NGBP_VERSION = 1


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_xbe_rdata(xbe_bytes: bytes) -> tuple[int, int]:
    """解析 XBE 區段表，回傳第 9 區段（.rdata）的 (raw_offset, raw_size)。"""
    if len(xbe_bytes) < 0x180 or xbe_bytes[:4] != b"XBEH":
        raise ValueError("無效的 XBE 檔頭")
    base = struct.unpack_from("<I", xbe_bytes, 0x104)[0]
    nsec, hdr = struct.unpack_from("<II", xbe_bytes, 0x11C)
    if nsec != 16:
        raise ValueError(f"非預期的 XBE 區段數：{nsec}")
    table_off = hdr - base
    # 第 9 區段為 .rdata（對應 ngbrecomp src/install.c）
    sec_off = table_off + 9 * 56
    _flags, _va, _vsize, raw, rsize = struct.unpack_from("<IIIII", xbe_bytes, sec_off)
    return raw, rsize


def build_ngbp(orig: bytes, mod: bytes) -> tuple[bytes, int, int]:
    """
    產生 NGBP v1 純異動差異補丁（gap=0，不包含任何未修改的原版位元組）。
    格式（little-endian）：
      4B magic 'NGBP' | u32 version=1 | u32 file_size | u32 run_count
      重複 run_count 次：u32 offset | u32 length | <length bytes>
    回傳 (raw_patch_bytes, run_count, changed_byte_count)。
    """
    if len(orig) != len(mod):
        raise ValueError(f"檔案大小不一致：{len(orig)} != {len(mod)}")
    n = len(orig)
    chunks = []
    run_count = 0
    changed_bytes = 0
    step = 4096
    cur_s = None
    cur_e = None

    for off in range(0, n, step):
        ca = orig[off : off + step]
        cb = mod[off : off + step]
        if ca == cb:
            if cur_s is not None:
                seg = mod[cur_s:cur_e]
                chunks.append(struct.pack("<II", cur_s, len(seg)))
                chunks.append(seg)
                run_count += 1
                changed_bytes += len(seg)
                cur_s = cur_e = None
            continue
        for k in range(len(ca)):
            if ca[k] != cb[k]:
                pos = off + k
                if cur_s is None:
                    cur_s = pos
                    cur_e = pos + 1
                elif pos == cur_e:
                    cur_e = pos + 1
                else:
                    seg = mod[cur_s:cur_e]
                    chunks.append(struct.pack("<II", cur_s, len(seg)))
                    chunks.append(seg)
                    run_count += 1
                    changed_bytes += len(seg)
                    cur_s = pos
                    cur_e = pos + 1
    if cur_s is not None:
        seg = mod[cur_s:cur_e]
        chunks.append(struct.pack("<II", cur_s, len(seg)))
        chunks.append(seg)
        run_count += 1
        changed_bytes += len(seg)

    header = NGBP_MAGIC + struct.pack("<III", NGBP_VERSION, n, run_count)
    return header + b"".join(chunks), run_count, changed_bytes


def apply_ngbp(orig: bytes, patch: bytes, offset_shift: int = 0) -> bytes:
    """離線自驗：將 NGBP v1 補丁套用至 orig 並回傳結果。"""
    if patch[:4] != NGBP_MAGIC:
        raise ValueError("NGBP magic 錯誤")
    ver, fsize, run_count = struct.unpack_from("<III", patch, 4)
    if ver != NGBP_VERSION:
        raise ValueError(f"不支援的 NGBP 版本：{ver}")
    if len(orig) != fsize and offset_shift == 0:
        raise ValueError(f"原檔大小不符：{len(orig)} != {fsize}")
    out = bytearray(orig)
    pos = 16
    for _ in range(run_count):
        off, length = struct.unpack_from("<II", patch, pos)
        pos += 8
        real_off = off + offset_shift
        out[real_off : real_off + length] = patch[pos : pos + length]
        pos += length
    if pos != len(patch):
        raise ValueError(f"補丁尾端多出未解析資料：{pos} != {len(patch)}")
    return bytes(out)


def zip_add_file(zf: zipfile.ZipFile, src_path: str, arcname: str, executable: bool = False):
    """將檔案寫入 ZIP，並統一文字檔編碼與換行（.ps1 UTF-8 BOM+CRLF、.bat CRLF、.sh/.py LF+0755）。"""
    data = open(src_path, "rb").read()
    lower = arcname.lower()
    if lower.endswith(".ps1"):
        txt = data.decode("utf-8-sig").lstrip("\ufeff").replace("\r\n", "\n").replace("\n", "\r\n")
        data = b"\xef\xbb\xbf" + txt.encode("utf-8")
        # 同步修正本機模板檔為 UTF-8 with BOM，確保本機亦符合規範
        if open(src_path, "rb").read() != data:
            open(src_path, "wb").write(data)
    elif lower.endswith(".bat"):
        txt = data.decode("utf-8-sig").lstrip("\ufeff").replace("\r\n", "\n").replace("\n", "\r\n")
        data = txt.encode("utf-8")
        if open(src_path, "rb").read() != data:
            open(src_path, "wb").write(data)
    elif lower.endswith((".sh", ".py")):
        txt = data.decode("utf-8-sig").lstrip("\ufeff").replace("\r\n", "\n")
        data = txt.encode("utf-8")
        if open(src_path, "rb").read() != data:
            open(src_path, "wb").write(data)
    zi = zipfile.ZipInfo(arcname)
    st = os.stat(src_path)
    zi.date_time = datetime.datetime.fromtimestamp(st.st_mtime).timetuple()[:6]
    zi.compress_type = zipfile.ZIP_DEFLATED
    if executable:
        zi.external_attr = (0o100755 << 16)
    else:
        zi.external_attr = (0o100644 << 16)
    zf.writestr(zi, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)


def main():
    ap = argparse.ArgumentParser(description="建立 NGBrecomp 繁體中文化社群發布 ZIP（NGBP v1 純差異補丁包）")
    ap.add_argument("--version", default="1.0", help="發布版本號（預設 1.0）")
    ap.add_argument("--rebuild", action="store_true", help="先執行 deploy.py --dry-run 重新建置目標檔")
    ap.add_argument("--mod-dir", default=None, help="指定已建置成品資料夾（預設直接讀取遊戲目錄已部署檔）")
    args = ap.parse_args()

    mod_source_dir = args.mod_dir
    if args.rebuild:
        print("正在執行 deploy.py --dry-run 重新建置繁中成品...")
        subprocess.run(["uv", "run", "--script", DEPLOY_SCRIPT, "--dry-run"], check=True)
        mod_source_dir = os.path.join(os.environ.get("TEMP", tempfile.gettempdir()), "ngb_tchinese")

    if not os.path.isdir(KIT_DIR):
        raise SystemExit(f"找不到發布套件模板目錄：{KIT_DIR}")

    pkg_name = f"NGBrecomp_TChinese_v{args.version}"
    os.makedirs(RELEASE_DIR, exist_ok=True)
    zip_path = os.path.join(RELEASE_DIR, f"{pkg_name}.zip")

    with tempfile.TemporaryDirectory(prefix="ngb_release_stage_") as stage_root:
        patches_dir = os.path.join(stage_root, "patches")
        os.makedirs(patches_dir, exist_ok=True)

        manifest_files = []
        tot_orig = 0
        tot_changed = 0
        tot_gz = 0

        print(f"開始產生 {len(TARGETS)} 個檔案的 NGBP v1 純差異補丁...")
        for fn, target in TARGETS:
            orig_path = os.path.join(GAME_FILES, fn + ".ngb_orig" if fn == "default.xbe" else fn)
            if not os.path.exists(orig_path):
                raise SystemExit(f"找不到原版檔案：{orig_path}")
            if mod_source_dir:
                mod_path = os.path.join(mod_source_dir, fn)
            else:
                mod_path = os.path.join(GAME_FILES, fn) if fn == "default.xbe" else os.path.join(MODS_DIR, fn)
            if not os.path.exists(mod_path):
                raise SystemExit(f"找不到已部署的繁中成品：{mod_path}（可加 --rebuild 重新建置）")

            orig_bytes = open(orig_path, "rb").read()
            mod_bytes = open(mod_path, "rb").read()
            raw_patch, run_count, changed_bytes = build_ngbp(orig_bytes, mod_bytes)
            if run_count == 0:
                raise SystemExit(f"{fn} 與原檔完全相同（0 處異動），請確認來源是否已部署繁中化！")

            # 立即離線自驗：把補丁套回原檔並確認逐位元組 SHA-256 完全一致
            rebuilt = apply_ngbp(orig_bytes, raw_patch)
            orig_sha = sha256_bytes(orig_bytes)
            mod_sha = sha256_bytes(mod_bytes)
            rebuilt_sha = sha256_bytes(rebuilt)
            if rebuilt_sha != mod_sha:
                raise SystemExit(f"{fn} 補丁自驗失敗：{rebuilt_sha} != {mod_sha}")

            patch_fn = f"{fn}.ngbp.gz"
            gz_bytes = gzip.compress(raw_patch, compresslevel=9, mtime=0)
            open(os.path.join(patches_dir, patch_fn), "wb").write(gz_bytes)

            entry = {
                "file": fn,
                "target": target,
                "patch": patch_fn,
                "size": len(orig_bytes),
                "orig_sha256": orig_sha,
                "patched_sha256": mod_sha,
                "patch_gz_sha256": sha256_bytes(gz_bytes),
                "runs": run_count,
                "changed_bytes": changed_bytes,
                "patch_gz_bytes": len(gz_bytes),
            }
            if fn == "default.xbe":
                rdata_raw, rdata_size = parse_xbe_rdata(orig_bytes)
                # 確認所有異動均嚴格落在 .rdata 區段內，確保相容 media-patched 美版光碟
                pos = 16
                for _ in range(run_count):
                    off, length = struct.unpack_from("<II", raw_patch, pos)
                    pos += 8 + length
                    if not (rdata_raw <= off and off + length <= rdata_raw + rdata_size):
                        raise SystemExit(f"default.xbe 異動超出 .rdata 區段：{off:#x}..{off+length:#x}")
                entry["rdata_section_index"] = 9
                entry["rdata_raw_offset"] = rdata_raw
                entry["rdata_size"] = rdata_size
                entry["orig_rdata_sha256"] = sha256_bytes(orig_bytes[rdata_raw : rdata_raw + rdata_size])
                entry["patched_rdata_sha256"] = sha256_bytes(mod_bytes[rdata_raw : rdata_raw + rdata_size])

            manifest_files.append(entry)
            tot_orig += len(orig_bytes)
            tot_changed += changed_bytes
            tot_gz += len(gz_bytes)
            print(f"  [OK] {fn:16s} -> {target:4s}  異動 {changed_bytes:10,d} B  補丁 {len(gz_bytes):9,d} B  ({run_count} 段)")

        manifest = {
            "name": "Ninja Gaiden Black Recompiled 繁體中文化模組",
            "id": "ngbrecomp-tchinese",
            "version": args.version,
            "build_date": datetime.date.today().isoformat(),
            "patch_format": "NGBP1-GZIP",
            "game_requirement": "Ninja Gaiden Black (Retail USA / NTSC-U, Title ID 5443000D) on ngbrecomp 0.9.57+ (tested on 0.9.73)",
            "file_count": len(manifest_files),
            "mods_file_count": sum(1 for e in manifest_files if e["target"] == "mods"),
            "total_changed_bytes": tot_changed,
            "total_patch_gz_bytes": tot_gz,
            "files": manifest_files,
        }
        manifest_path = os.path.join(patches_dir, "manifest.json")
        with open(manifest_path, "w", encoding="utf-8", newline="\n") as mf:
            json.dump(manifest, mf, ensure_ascii=False, indent=2)
            mf.write("\n")

        # 組裝 ZIP
        tmp_zip = zip_path + ".tmp"
        with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            # 1. release_kit 靜態檔案（README.md、install/uninstall 腳本、授權檔）
            for dirpath, _dirnames, filenames in os.walk(KIT_DIR):
                for fn in sorted(filenames):
                    full = os.path.join(dirpath, fn)
                    rel = os.path.relpath(full, KIT_DIR).replace("\\", "/")
                    is_exec = fn.endswith(".sh")
                    zip_add_file(zf, full, f"{pkg_name}/{rel}", executable=is_exec)
            # 2. patches/manifest.json 與 28 個 .ngbp.gz
            zip_add_file(zf, manifest_path, f"{pkg_name}/patches/manifest.json")
            for entry in manifest_files:
                pfull = os.path.join(patches_dir, entry["patch"])
                zip_add_file(zf, pfull, f"{pkg_name}/patches/{entry['patch']}")

        os.replace(tmp_zip, zip_path)

    # 同步一份社群用 README.md 到 release/ 根目錄方便直接檢視或貼到 GitHub / 巴哈姆特
    src_readme = os.path.join(KIT_DIR, "README.md")
    dst_readme = os.path.join(RELEASE_DIR, "README.md")
    shutil.copy2(src_readme, dst_readme)

    zip_size = os.path.getsize(zip_path)
    zip_sha = sha256_bytes(open(zip_path, "rb").read())
    sha_path = os.path.join(RELEASE_DIR, f"{pkg_name}.zip.sha256.txt")
    with open(sha_path, "w", encoding="utf-8", newline="\n") as sf:
        sf.write(f"{zip_sha}  {pkg_name}.zip\n")

    print("")
    print("=== 打包完成 ===")
    print(f"原檔總大小：{tot_orig / 1048576:.2f} MB（未內含於發布包）")
    print(f"異動位元組：{tot_changed / 1048576:.2f} MB -> 差異補丁總計 {tot_gz / 1048576:.2f} MB")
    print(f"發布 ZIP  ：{zip_path} ({zip_size:,d} bytes / {zip_size / 1048576:.2f} MB)")
    print(f"ZIP SHA256：{zip_sha}")
    print(f"社群 README：{dst_readme}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
