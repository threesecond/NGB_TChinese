#!/usr/bin/env python3
"""
Ninja Gaiden Black Recompiled 繁體中文化安裝／還原程式（跨平台，僅使用 Python 3 標準函式庫）。
支援 Linux、Steam Deck（標準安裝與 portable.txt 可攜模式）以及 Windows。
"""

import argparse
import datetime
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import sys
import time

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
KIT_ROOT = os.path.dirname(SCRIPT_DIR)
PATCH_DIR = os.path.join(KIT_ROOT, "patches")
MANIFEST_PATH = os.path.join(PATCH_DIR, "manifest.json")

NGBP_MAGIC = b"NGBP"
NGBP_VERSION = 1


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_xbe_rdata(xbe_bytes: bytes):
    if len(xbe_bytes) < 0x180 or xbe_bytes[:4] != b"XBEH":
        return None
    base = struct.unpack_from("<I", xbe_bytes, 0x104)[0]
    nsec, hdr = struct.unpack_from("<II", xbe_bytes, 0x11C)
    if nsec != 16:
        return None
    table_off = hdr - base
    sec_off = table_off + 9 * 56
    if sec_off + 24 > len(xbe_bytes):
        return None
    raw, rsize = struct.unpack_from("<II", xbe_bytes, sec_off + 12)
    if raw + rsize > len(xbe_bytes):
        return None
    return raw, rsize


def apply_ngbp(orig: bytes, patch: bytes, offset_shift: int = 0) -> bytes:
    if len(patch) < 16 or patch[:4] != NGBP_MAGIC:
        raise ValueError("無效的 NGBP 補丁檔頭")
    ver, fsize, run_count = struct.unpack_from("<III", patch, 4)
    if ver != NGBP_VERSION:
        raise ValueError(f"不支援的 NGBP 補丁版本：{ver}")
    if offset_shift == 0 and len(orig) != fsize:
        raise ValueError(f"原檔大小不符（實際 {len(orig)} bytes，預期 {fsize} bytes）")
    out = bytearray(orig)
    pos = 16
    for _ in range(run_count):
        off, length = struct.unpack_from("<II", patch, pos)
        pos += 8
        real_off = off + offset_shift
        out[real_off : real_off + length] = patch[pos : pos + length]
        pos += length
    if pos != len(patch):
        raise ValueError(f"補丁解析未對齊結尾：{pos} != {len(patch)}")
    return bytes(out)


def find_app_binary(app_dir: str):
    if not app_dir or not os.path.isdir(app_dir):
        return None
    for nm in (
        "NinjaGaidenBlack-x86_64.AppImage",
        "NinjaGaidenBlack.AppImage",
        "NinjaGaidenBlack",
        "NinjaGaidenBlack.exe",
    ):
        p = os.path.join(app_dir, nm)
        if os.path.isfile(p):
            return p
    return None


def resolve_layout(app_dir_in: str, game_dir_in: str, save_dir_in: str, config_dir_in: str):
    app_dir = app_dir_in or ""
    if app_dir and os.path.isfile(app_dir):
        app_dir = os.path.dirname(os.path.abspath(app_dir))
    elif app_dir:
        app_dir = os.path.abspath(app_dir)

    if not app_dir:
        for cand in (KIT_ROOT, os.path.dirname(KIT_ROOT), os.getcwd()):
            if find_app_binary(cand):
                app_dir = os.path.abspath(cand)
                break

    portable = bool(app_dir and os.path.isfile(os.path.join(app_dir, "portable.txt")))
    mode = "Portable" if portable else "Standard"

    save_dir = save_dir_in or os.environ.get("NGB_SAVE_DIR", "")
    cfg_dir = config_dir_in or os.environ.get("NGB_CONFIG_DIR", "")

    if not save_dir:
        if portable:
            save_dir = os.path.join(app_dir, "userdata")
        elif os.name == "nt":
            save_dir = os.path.join(os.environ.get("LOCALAPPDATA", "."), "NinjaGaidenBlack")
        else:
            xdg_data = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
            save_dir = os.path.join(xdg_data, "NinjaGaidenBlack")

    if not cfg_dir:
        if portable:
            cfg_dir = save_dir
        elif os.name == "nt":
            cfg_dir = os.path.join(os.environ.get("APPDATA", "."), "NinjaGaidenBlack")
        else:
            xdg_cfg = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
            cfg_dir = os.path.join(xdg_cfg, "NinjaGaidenBlack")

    game_dir = game_dir_in or os.environ.get("NGB_GAME_DIR", "")
    if not game_dir:
        tries = [os.path.join(save_dir, "game")]
        if app_dir:
            tries.append(os.path.join(app_dir, "game"))
        loc_file = os.path.join(save_dir, "game-location.txt")
        if os.path.isfile(loc_file):
            first = open(loc_file, encoding="utf-8", errors="ignore").readline().strip()
            if first:
                tries.append(first)
        for d in tries:
            if os.path.isfile(os.path.join(d, "default.xbe")):
                game_dir = os.path.abspath(d)
                break

    return {
        "mode": mode,
        "app_dir": app_dir,
        "app_bin": find_app_binary(app_dir) if app_dir else None,
        "save_dir": os.path.abspath(save_dir),
        "mods_dir": os.path.join(os.path.abspath(save_dir), "mods"),
        "game_dir": os.path.abspath(game_dir) if game_dir else "",
        "config_dir": os.path.abspath(cfg_dir),
        "settings_path": os.path.join(os.path.abspath(cfg_dir), "settings.ini"),
    }


def update_settings_ini(settings_path: str):
    os.makedirs(os.path.dirname(settings_path), exist_ok=True)
    if os.path.isfile(settings_path):
        lines = open(settings_path, encoding="utf-8", errors="replace").read().splitlines()
        found = False
        out = []
        for line in lines:
            if re.match(r"^\s*text_language\s*=", line):
                out.append("text_language = japanese")
                found = True
            else:
                out.append(line)
        if not found:
            out.append("text_language = japanese")
        with open(settings_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(out) + "\n")
    else:
        with open(settings_path, "w", encoding="utf-8", newline="\n") as f:
            f.write("# Ninja Gaiden Black settings (the settings screen writes this file)\n")
            f.write("defaults = 5\n")
            f.write("text_language = japanese\n")


def write_posix_launcher(app_dir: str, app_bin: str) -> str:
    launcher_path = os.path.join(app_dir, "play_ngb_tchinese.sh")
    rel_bin = os.path.basename(app_bin)
    content = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"\n'
        "export NGB_ANY_XBE=1\n"
        f'exec "$DIR/{rel_bin}" "$@"\n'
    )
    with open(launcher_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
    st = os.stat(launcher_path)
    os.chmod(launcher_path, st.st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return launcher_path


def do_install(args):
    if not os.path.isfile(MANIFEST_PATH):
        raise SystemExit(f"找不到補丁清單：{MANIFEST_PATH}")
    manifest = json.load(open(MANIFEST_PATH, encoding="utf-8"))

    print("============================================================")
    print(f"  Ninja Gaiden Black Recompiled 繁體中文化安裝程式 v{manifest['version']}")
    print("============================================================")

    layout = resolve_layout(args.app_dir, args.game_dir, args.save_dir, args.config_dir)
    if not layout["game_dir"] or not os.path.isfile(os.path.join(layout["game_dir"], "default.xbe")):
        raise SystemExit(
            "找不到已安裝的遊戲資料夾（需包含 default.xbe）。\n"
            "請先執行一次 NinjaGaidenBlack 完成美版光碟匯入，或以 --game-dir / --app-dir 指定路徑。"
        )

    print("偵測到的安裝配置：")
    print(f"  安裝模式   : {'可攜模式 (portable.txt)' if layout['mode'] == 'Portable' else '標準安裝模式'}")
    print(f"  主程式目錄 : {layout['app_dir'] or '（未指定，略過產生啟動腳本）'}")
    print(f"  遊戲資料夾 : {layout['game_dir']}")
    print(f"  Mods 目錄  : {layout['mods_dir']}")
    print(f"  設定檔     : {layout['settings_path']}")
    print("")
    if not args.yes:
        ans = input("確認開始安裝？[Y/n] ").strip()
        if ans and not ans.lower().startswith("y"):
            print("已取消安裝。")
            return

    os.makedirs(layout["mods_dir"], exist_ok=True)
    t0 = time.monotonic()
    installed_mods = []
    files = manifest["files"]
    total = len(files)

    for idx, entry in enumerate(files, 1):
        fn = entry["file"]
        patch_path = os.path.join(PATCH_DIR, entry["patch"])
        if not os.path.isfile(patch_path):
            raise SystemExit(f"遺失補丁檔：{patch_path}")
        gz_raw = open(patch_path, "rb").read()
        if sha256_bytes(gz_raw) != entry["patch_gz_sha256"]:
            raise SystemExit(f"補丁檔校驗失敗：{fn}")
        patch_bytes = gzip.decompress(gz_raw)

        if entry["target"] == "game" and fn == "default.xbe":
            xbe_path = os.path.join(layout["game_dir"], "default.xbe")
            bak_path = xbe_path + ".ngb_orig"
            src_path = bak_path if os.path.isfile(bak_path) else xbe_path
            need_backup = not os.path.isfile(bak_path)

            orig_bytes = open(src_path, "rb").read()
            orig_sha = sha256_bytes(orig_bytes)
            exact_match = orig_sha == entry["orig_sha256"]
            offset_shift = 0

            if not exact_match:
                rinfo = parse_xbe_rdata(orig_bytes)
                if not rinfo or rinfo[1] != entry["rdata_size"]:
                    raise SystemExit(f"default.xbe 不是美版零售 NTSC-U 版本或已被修改：{src_path}")
                rdata_sha = sha256_bytes(orig_bytes[rinfo[0] : rinfo[0] + rinfo[1]])
                if rdata_sha != entry["orig_rdata_sha256"]:
                    raise SystemExit(f"default.xbe .rdata 區段雜湊不符：{src_path}")
                offset_shift = rinfo[0] - entry["rdata_raw_offset"]
                print(f"  [{idx:2d}/{total}] 偵測到 media-patched 美版 default.xbe（.rdata 校驗通過，位移補正 {offset_shift}）")

            if need_backup:
                shutil.copy2(xbe_path, bak_path)

            patched = apply_ngbp(orig_bytes, patch_bytes, offset_shift)
            if exact_match:
                if sha256_bytes(patched) != entry["patched_sha256"]:
                    raise SystemExit("default.xbe 修補後 SHA-256 驗證失敗！")
            else:
                rinfo2 = parse_xbe_rdata(patched)
                if sha256_bytes(patched[rinfo2[0] : rinfo2[0] + rinfo2[1]]) != entry["patched_rdata_sha256"]:
                    raise SystemExit("default.xbe 修補後 .rdata 驗證失敗！")

            tmp_out = xbe_path + ".ngb_tmp"
            open(tmp_out, "wb").write(patched)
            os.replace(tmp_out, xbe_path)
            print(f"  [{idx:2d}/{total}] {fn:<16s} -> game/default.xbe（原檔備份 default.xbe.ngb_orig）")
        else:
            orig_path = os.path.join(layout["game_dir"], fn)
            if not os.path.isfile(orig_path):
                raise SystemExit(f"找不到原版遊戲檔：{orig_path}")
            orig_bytes = open(orig_path, "rb").read()
            if sha256_bytes(orig_bytes) != entry["orig_sha256"]:
                raise SystemExit(f"{fn} 原檔 SHA-256 不符（請確認為美版零售 NTSC-U 光碟資料）。")
            patched = apply_ngbp(orig_bytes, patch_bytes)
            if sha256_bytes(patched) != entry["patched_sha256"]:
                raise SystemExit(f"{fn} 修補後 SHA-256 驗證失敗！")
            dst_path = os.path.join(layout["mods_dir"], fn)
            tmp_out = dst_path + ".ngb_tmp"
            open(tmp_out, "wb").write(patched)
            os.replace(tmp_out, dst_path)
            installed_mods.append(fn)
            print(f"  [{idx:2d}/{total}] {fn:<16s} -> mods/{fn}")

    update_settings_ini(layout["settings_path"])
    print(f"已更新設定檔：{layout['settings_path']}（text_language = japanese）")

    launcher_path = ""
    if os.name != "nt" and layout["app_dir"] and layout["app_bin"]:
        launcher_path = write_posix_launcher(layout["app_dir"], layout["app_bin"])
        print(f"已建立啟動腳本：{launcher_path}")

    receipt = {
        "mod_id": manifest["id"],
        "version": manifest["version"],
        "installed_at": datetime.datetime.now().isoformat(),
        "mode": layout["mode"],
        "app_dir": layout["app_dir"],
        "game_data_dir": layout["game_dir"],
        "save_dir": layout["save_dir"],
        "mods_dir": layout["mods_dir"],
        "settings_path": layout["settings_path"],
        "launcher_path": launcher_path,
        "mods_files": installed_mods,
    }
    receipt_path = os.path.join(layout["save_dir"], "ngb_tchinese_installed.json")
    with open(receipt_path, "w", encoding="utf-8", newline="\n") as rf:
        json.dump(receipt, rf, ensure_ascii=False, indent=2)
        rf.write("\n")

    elapsed = time.monotonic() - t0
    print("")
    print("============================================================")
    print(f"安裝完成！共處理 {total} 個檔案，耗時 {elapsed:.1f} 秒。")
    if launcher_path:
        print(f"桌面模式請執行：{launcher_path}")
    print("Steam Deck Game Mode 請於 Steam 啟動選項加入：")
    print("  NGB_ANY_XBE=1 %command%")
    print("（若原需 APPIMAGE_EXTRACT_AND_RUN=1，則設為 NGB_ANY_XBE=1 APPIMAGE_EXTRACT_AND_RUN=1 %command%）")
    print("============================================================")


def do_uninstall(args):
    layout = resolve_layout(args.app_dir, args.game_dir, args.save_dir, args.config_dir)
    receipt_path = os.path.join(layout["save_dir"], "ngb_tchinese_installed.json")
    rec = json.load(open(receipt_path, encoding="utf-8")) if os.path.isfile(receipt_path) else None

    if rec:
        game_dir = args.game_dir or rec.get("game_data_dir", "")
        mods_dir = rec.get("mods_dir", "")
        launcher_path = rec.get("launcher_path", "")
        mods_files = rec.get("mods_files", [])
    else:
        game_dir = layout["game_dir"]
        mods_dir = layout["mods_dir"]
        launcher_path = os.path.join(layout["app_dir"], "play_ngb_tchinese.sh") if layout["app_dir"] else ""
        manifest = json.load(open(MANIFEST_PATH, encoding="utf-8")) if os.path.isfile(MANIFEST_PATH) else {"files": []}
        mods_files = [e["file"] for e in manifest["files"] if e.get("target") == "mods"]

    print("============================================================")
    print("  Ninja Gaiden Black Recompiled 繁體中文化還原程式")
    print("============================================================")
    print(f"  遊戲資料夾 : {game_dir}")
    print(f"  Mods 目錄  : {mods_dir}（僅移除本模組 {len(mods_files)} 個 .afs）")
    if not args.yes:
        ans = input("確認移除繁體中文化並還原原版？[Y/n] ").strip()
        if ans and not ans.lower().startswith("y"):
            print("已取消還原。")
            return

    if game_dir:
        xbe_path = os.path.join(game_dir, "default.xbe")
        bak_path = xbe_path + ".ngb_orig"
        if os.path.isfile(bak_path):
            os.replace(bak_path, xbe_path)
            print(f"已還原原版：{xbe_path}")
        else:
            print(f"未找到備份檔 {bak_path}（可能已還原過）。")

    removed = 0
    if mods_dir and os.path.isdir(mods_dir):
        for fn in mods_files:
            p = os.path.join(mods_dir, fn)
            if os.path.isfile(p):
                os.remove(p)
                removed += 1
    print(f"已自 mods/ 移除 {removed} 個中文化 .afs 檔案（其他 Mod 保留未動）。")

    if launcher_path and os.path.isfile(launcher_path):
        os.remove(launcher_path)
        print(f"已移除啟動腳本：{launcher_path}")
    if os.path.isfile(receipt_path):
        os.remove(receipt_path)

    print("還原完成！")


def main():
    ap = argparse.ArgumentParser(description="NGBrecomp 繁體中文化跨平台安裝／還原程式")
    ap.add_argument("action", choices=["install", "uninstall"], help="執行安裝或還原")
    ap.add_argument("--app-dir", default="", help="NinjaGaidenBlack 主程式或 AppImage 所在資料夾")
    ap.add_argument("--game-dir", default="", help="已解壓的遊戲資料夾（包含 default.xbe）")
    ap.add_argument("--save-dir", default="", help="存檔與 mods 所在的資料夾")
    ap.add_argument("--config-dir", default="", help="settings.ini 所在的資料夾")
    ap.add_argument("-y", "--yes", action="store_true", help="略過互動確認")
    args = ap.parse_args()

    if args.action == "install":
        do_install(args)
    else:
        do_uninstall(args)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
