# /// script
# requires-python = ">=3.10"
# dependencies = ["pillow"]
# ///
"""
從遊戲原始封裝檔（spr.afs、demo.afs、cmn.afs）解出含有英文／日文文字的圖片
（50 組地圖＋主要介面／標題／系統圖片），依語系分開輸出至 NGB_TChinese/images/：

  NGB_TChinese/images/
  ├── en/
  │   ├── maps/      # 50 張英文地圖（01_ys_1f.png ～ 50_vglmapup.png）
  │   └── ui/        # 英文版介面／標題／系統文字圖片
  ├── jp/
  │   ├── maps/      # 50 張日文地圖（01_ys_1fj.png ～ 50_vglmpupj.png）
  │   └── ui/        # 日文版介面／標題／系統文字圖片
  └── index.csv      # 完整對照表（來源 AFS、.spr 檔名、貼圖索引、格式、尺寸、配對檔名）

用法（在專案根目錄）：
  uv run --script NGB_TChinese/tools/extract_images.py
"""

from __future__ import annotations

import csv
import os
import struct

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TCH = os.path.join(ROOT, "NGB_TChinese")
OUT_ROOT = os.path.join(TCH, "images")
GAME_DIR = os.environ.get("NGB_GAME_DIR", r"C:\XboxGames\NinjaGaidenBlack")
GAME_FILES = os.path.join(GAME_DIR, "userdata", "game")

FMT_NAMES = {0x0B: "P8", 0x19: "A8", 0x06: "A8R8G8B8"}

# spr.afs 中 50 組地圖的固定子檔區間：159..208 英文、209..258 日文（一一對應）
MAP_EN_START, MAP_JP_START, MAP_COUNT = 159, 209, 50

# 含英／日文文字的介面／標題／系統圖片清單：
# (語系, 來源AFS, spr檔名, 貼圖索引, 輸出檔名(不含.png), 說明, 配對鍵)
UI_SPECS: list[tuple[str, str, str, int, str, str, str]] = [
    # --- 章節開頭標題（cpstart.spr：英日都在同一個 .spr 內）---
    ("en", "spr.afs", "cpstart.spr", 0, "cpstart_00_press_start", "章節卡 Press START button", ""),
    ("en", "spr.afs", "cpstart.spr", 1, "cpstart_01_press_start_glow", "章節卡 Press START button（光暈）", ""),
    ("en", "spr.afs", "cpstart.spr", 4, "cpstart_04_chapter", "章節卡 CHAPTER 框", ""),
    ("en", "spr.afs", "cpstart.spr", 5, "cpstart_05_chapter_glow", "章節卡 CHAPTER 框（光暈）", ""),
    ("en", "spr.afs", "cpstart.spr", 6, "cpstart_06_ch_titles_01_12", "章節標題 第1-12章（英文）", "cpstart_ch_01_12"),
    ("en", "spr.afs", "cpstart.spr", 7, "cpstart_07_ch_titles_13_15", "章節標題 第13-15章（英文）", "cpstart_ch_13_15"),
    ("en", "spr.afs", "cpstart.spr", 8, "cpstart_08_ch_title_16", "章節標題 第16章 The Core（英文）", "cpstart_ch_16"),
    ("en", "spr.afs", "cpstart.spr", 9, "cpstart_09_ch_titles_01_12_glow", "章節標題 第1-12章 英文光暈", "cpstart_ch_01_12_glow"),
    ("en", "spr.afs", "cpstart.spr", 10, "cpstart_10_ch_titles_13_15_glow", "章節標題 第13-15章 英文光暈", "cpstart_ch_13_15_glow"),
    ("en", "spr.afs", "cpstart.spr", 11, "cpstart_11_ch_title_16_glow", "章節標題 第16章 英文光暈", "cpstart_ch_16_glow"),
    ("jp", "spr.afs", "cpstart.spr", 12, "cpstart_12_ch_titles_01_12_jp", "章節標題 第1-12章（日文）", "cpstart_ch_01_12"),
    ("jp", "spr.afs", "cpstart.spr", 13, "cpstart_13_ch_titles_13_15_jp", "章節標題 第13-15章（日文）", "cpstart_ch_13_15"),
    ("jp", "spr.afs", "cpstart.spr", 14, "cpstart_14_ch_title_16_jp", "章節標題 第16章 黒龍丸（日文）", "cpstart_ch_16"),
    ("jp", "spr.afs", "cpstart.spr", 15, "cpstart_15_ch_titles_01_12_jp_glow", "章節標題 第1-12章 日文光暈", "cpstart_ch_01_12_glow"),
    ("jp", "spr.afs", "cpstart.spr", 16, "cpstart_16_ch_titles_13_15_jp_glow", "章節標題 第13-15章 日文光暈", "cpstart_ch_13_15_glow"),
    ("jp", "spr.afs", "cpstart.spr", 17, "cpstart_17_ch_title_16_jp_glow", "章節標題 第16章 日文光暈", "cpstart_ch_16_glow"),

    # --- 警告標題（warning.spr）與日版暴力警告（violence.spr）---
    ("en", "spr.afs", "warning.spr", 0, "warning_00_warnings", "開機警告標題 Warnings", "warning_title"),
    ("jp", "spr.afs", "warning.spr", 1, "warning_01_keikoku_jp", "開機警告標題 警告（日文）", "warning_title"),
    ("jp", "spr.afs", "violence.spr", 0, "violence_00_jp", "暴力・恐怖表現警告（日文）", ""),

    # --- 過關結算（clear.spr、allclr.spr）---
    ("en", "spr.afs", "clear.spr", 0, "clear_00_chapter_cleared", "過關橫幅 CHAPTER CLEARED", ""),
    ("en", "spr.afs", "clear.spr", 4, "clear_04_all_cleared", "全破橫幅 ALL CLEARED", ""),
    ("en", "spr.afs", "clear.spr", 9, "clear_09_press_start", "過關 Press START button", ""),
    ("en", "spr.afs", "clear.spr", 10, "clear_10_press_start_glow", "過關 Press START button（光暈）", ""),
    ("en", "spr.afs", "clear.spr", 11, "clear_11_labels", "結算項目 Clear Time/Kill/Essence/Ninpo/Karma", ""),
    ("en", "spr.afs", "clear.spr", 12, "clear_12_karma", "結算 Karma", ""),
    ("en", "spr.afs", "clear.spr", 23, "clear_23_ranks_en", "評價稱號（英文 MASTER..NINJA）", "clear_ranks"),
    ("en", "spr.afs", "allclr.spr", 0, "allclr_00_ranks_en", "全破評價稱號（英文）", ""),
    ("jp", "spr.afs", "clear.spr", 14, "clear_14_rank_ninken_jp", "評價稱號 忍犬（日文漢字書法）", "clear_ranks"),
    ("jp", "spr.afs", "clear.spr", 15, "clear_15_rank_genin_jp", "評價稱號 下忍（日文漢字書法）", "clear_ranks"),
    ("jp", "spr.afs", "clear.spr", 16, "clear_16_rank_jonin_jp", "評價稱號 上忍（日文漢字書法）", "clear_ranks"),
    ("jp", "spr.afs", "clear.spr", 17, "clear_17_rank_toryo_jp", "評價稱號 頭領（日文漢字書法）", "clear_ranks"),
    ("jp", "spr.afs", "clear.spr", 18, "clear_18_rank_chonin_jp", "評價稱號 超忍（日文漢字書法）", "clear_ranks"),

    # --- 任務模式開頭與結算（mis_start.spr、mis_clear.spr、mis_menu.spr、btl_menu.spr）---
    ("en", "spr.afs", "mis_start.spr", 0, "mis_start_00_battle", "任務進關 BATTLE", ""),
    ("en", "spr.afs", "mis_start.spr", 1, "mis_start_01_battle_glow", "任務進關 BATTLE（光暈）", ""),
    ("en", "spr.afs", "mis_start.spr", 2, "mis_start_02_mission", "任務進關 MISSION", "mis_start_title"),
    ("en", "spr.afs", "mis_start.spr", 3, "mis_start_03_mission_glow", "任務進關 MISSION（光暈）", "mis_start_title"),
    ("jp", "spr.afs", "mis_start.spr", 4, "mis_start_04_ninmu_jp", "任務進關 任務（書法）", "mis_start_title"),
    ("jp", "spr.afs", "mis_clear.spr", 0, "mis_clear_00_ninmu_kanryo_jp", "任務完成 任務完了（書法）", "mis_clear_title"),
    ("en", "spr.afs", "mis_clear.spr", 1, "mis_clear_01_mission_completed", "任務完成 MISSION COMPLETED", "mis_clear_title"),
    ("en", "spr.afs", "mis_clear.spr", 2, "mis_clear_02_mission_completed_glow", "任務完成 MISSION COMPLETED（光暈）", "mis_clear_title"),
    ("en", "spr.afs", "mis_clear.spr", 3, "mis_clear_03_finished_battle", "任務完成 FINISHED BATTLE", ""),
    ("en", "spr.afs", "mis_clear.spr", 4, "mis_clear_04_finished_battle_glow", "任務完成 FINISHED BATTLE（光暈）", ""),
    ("en", "spr.afs", "mis_clear.spr", 6, "mis_clear_06_new_record", "任務新紀錄 New Record", ""),
    ("en", "spr.afs", "mis_menu.spr", 0, "mis_menu_00_mission_selection", "任務選單標題 MISSION SELECTION", ""),
    ("en", "spr.afs", "mis_menu.spr", 1, "mis_menu_01_info_bar", "任務選單 Information Press start to back.", ""),
    ("en", "spr.afs", "btl_menu.spr", 0, "btl_menu_00_missions", "任務選單標題 MISSIONS", ""),
    ("en", "spr.afs", "btl_menu.spr", 4, "btl_menu_04_info_bar", "任務選單 Information Press start to back.", ""),

    # --- GAME OVER ---
    ("en", "spr.afs", "gameover.spr", 0, "gameover_00_left", "GAME OVER 左半", ""),
    ("en", "spr.afs", "gameover.spr", 1, "gameover_01_right", "GAME OVER 右半 R", ""),
    ("en", "spr.afs", "gameover.spr", 2, "gameover_02_glow_yesno", "GAME OVER 光暈＋Yes/No", ""),

    # --- 商店（shop.spr）---
    ("en", "spr.afs", "shop.spr", 7, "shop_07_total", "商店 Total", ""),
    ("en", "spr.afs", "shop.spr", 9, "shop_09_tabs", "商店分頁 SHOP/BLACKSMITH/TALK", ""),
    ("en", "spr.afs", "shop.spr", 11, "shop_11_info_bar", "商店 Information Press start to back.", ""),
    ("en", "spr.afs", "shop.spr", 13, "shop_13_select", "商店 Select", ""),
    ("en", "spr.afs", "shop.spr", 14, "shop_14_cancel", "商店 Cancel", ""),
    ("en", "spr.afs", "shop.spr", 19, "shop_19_signboard", "村正商店招牌 MURAMASA'S WEAPONS AND TOOLS", ""),
    ("en", "spr.afs", "shop.spr", 20, "shop_20_new", "商店 New 標章", ""),
    ("en", "spr.afs", "shop.spr", 21, "shop_21_soldout_l", "商店 Sold-out（大）", ""),
    ("en", "spr.afs", "shop.spr", 22, "shop_22_soldout_s", "商店 Sold-out（小）", ""),
    ("en", "spr.afs", "shop.spr", 29, "shop_29_level", "商店 LEVEL", ""),
    ("en", "spr.afs", "shop.spr", 34, "shop_34_max", "商店 MAX", ""),

    # --- 存讀檔（saveload.spr、nosave.spr、dmgsave.spr）---
    ("en", "spr.afs", "saveload.spr", 1, "saveload_01_save_game", "存檔標題 SAVE GAME", ""),
    ("en", "spr.afs", "saveload.spr", 2, "saveload_02_load_game", "讀檔標題 LOAD GAME", ""),
    ("en", "spr.afs", "saveload.spr", 27, "saveload_27_headers", "存檔欄位 CHAPTER/SAVE POINT/PLAY TIME/KARMA", ""),
    ("en", "spr.afs", "saveload.spr", 28, "saveload_28_diff_gamertag", "存檔欄位 DIFFICULTY GAMERT(AG)", ""),
    ("en", "spr.afs", "saveload.spr", 29, "saveload_29_ag", "存檔欄位 AG", ""),
    ("en", "spr.afs", "saveload.spr", 31, "saveload_31_mnt", "Master Ninja Tournament 標章", ""),
    ("en", "spr.afs", "saveload.spr", 34, "saveload_34_info_bar", "存讀檔 Information Press start to back.", ""),
    ("en", "spr.afs", "saveload.spr", 36, "saveload_36_select", "存讀檔 Select", ""),
    ("en", "spr.afs", "saveload.spr", 37, "saveload_37_cancel", "存讀檔 Cancel", ""),
    ("en", "spr.afs", "saveload.spr", 38, "saveload_38_complete", "存檔標章 COMPLETE", ""),
    ("en", "spr.afs", "saveload.spr", 39, "saveload_39_successive_play", "存檔標章 Successive Play", ""),
    ("en", "spr.afs", "saveload.spr", 40, "saveload_40_mission_headers", "任務存檔欄位 MISSION/SAVE POINT/PLAY TIME/KARMA", ""),
    ("en", "spr.afs", "saveload.spr", 41, "saveload_41_mission", "存檔標章 MISSION", ""),
    ("en", "spr.afs", "nosave.spr", 0, "nosave_00_empty", "空存檔槽 Empty", ""),
    ("en", "spr.afs", "dmgsave.spr", 0, "dmgsave_00_damaged", "損毀存檔槽 Damaged Game", ""),

    # --- 選項／劇院／服裝／主選單／暫停選單／標題／HUD ---
    ("en", "spr.afs", "option.spr", 2, "option_02_options", "選項標題 OPTIONS", ""),
    ("en", "spr.afs", "option.spr", 11, "option_11_subheaders", "選項子標題（GENERAL/AUDIO/CONTROLLER/...）", ""),
    ("en", "spr.afs", "option.spr", 12, "option_12_info_bar", "選項 Information Press start to back.", ""),
    ("en", "spr.afs", "theater.spr", 2, "theater_02_bar", "劇院橫幅 THEATER", ""),
    ("en", "spr.afs", "theater.spr", 12, "theater_12_title", "劇院標題 THEATER", ""),
    ("en", "spr.afs", "cos_menu.spr", 0, "cos_menu_00_title", "服裝選單 COSTUME SELECTION", ""),
    ("en", "demo.afs", "main_menu.spr", 0, "main_menu_00_main_menu", "主選單標題 MAIN MENU", ""),
    ("en", "demo.afs", "main_menu.spr", 1, "main_menu_01_difficulty", "難度選擇 DIFFICULTY SELECTION", ""),
    ("en", "demo.afs", "main_menu.spr", 2, "main_menu_02_missions", "任務標題 MISSIONS", ""),
    ("en", "demo.afs", "main_menu.spr", 3, "main_menu_03_info_bar", "主選單 Information Press start to back.", ""),
    ("en", "demo.afs", "demo.spr", 2, "demo_02_logo_ng", "標題標誌 NINJA GAIDEN", ""),
    ("en", "demo.afs", "demo.spr", 3, "demo_03_logo_black", "標題標誌 BLACK", ""),
    ("en", "demo.afs", "demo.spr", 7, "demo_07_press_start", "標題畫面 PRESS START BUTTON", ""),
    ("en", "demo.afs", "demo.spr", 8, "demo_08_press_start_glow", "標題畫面 PRESS START BUTTON（光暈）", ""),
    ("en", "demo.afs", "demo.spr", 10, "demo_10_copyright", "版權文字 ©TECMO", ""),
    ("en", "demo.afs", "game.spr", 35, "game_35_hits", "連擊數 HITS", ""),
    ("en", "demo.afs", "game.spr", 46, "game_46_hits_glow", "連擊數 HITS（光暈）", ""),
    ("en", "cmn.afs", "menu.spr", 7, "menu_07_exit", "暫停選單 Exit", ""),
    ("en", "cmn.afs", "menu.spr", 8, "menu_08_item", "暫停選單 Item", ""),
    ("en", "cmn.afs", "menu.spr", 9, "menu_09_map", "暫停選單 Map", ""),
    ("en", "cmn.afs", "menu.spr", 10, "menu_10_ninpo", "暫停選單 Ninpo", ""),
    ("en", "cmn.afs", "menu.spr", 11, "menu_11_weapon", "暫停選單 Weapon", ""),
    ("en", "cmn.afs", "menu.spr", 12, "menu_12_info", "暫停選單 Info", ""),
    ("en", "cmn.afs", "menu.spr", 13, "menu_13_exit_sel", "暫停選單 Exit（選取）", ""),
    ("en", "cmn.afs", "menu.spr", 14, "menu_14_item_sel", "暫停選單 Item（選取）", ""),
    ("en", "cmn.afs", "menu.spr", 15, "menu_15_map_sel", "暫停選單 Map（選取）", ""),
    ("en", "cmn.afs", "menu.spr", 16, "menu_16_ninpo_sel", "暫停選單 Ninpo（選取）", ""),
    ("en", "cmn.afs", "menu.spr", 17, "menu_17_weapon_sel", "暫停選單 Weapon（選取）", ""),
    ("en", "cmn.afs", "menu.spr", 18, "menu_18_info_sel", "暫停選單 Info（選取）", ""),
    ("en", "cmn.afs", "menu.spr", 25, "menu_25_info_bar", "暫停選單 Information Press start to back.", ""),
    ("en", "cmn.afs", "menu.spr", 66, "menu_66_level", "暫停選單 LEVEL", ""),
    ("en", "cmn.afs", "menu.spr", 69, "menu_69_kakusyuku", "地圖提示 L R Kakusyuku（日文「拡縮」羅馬字殘留）", ""),
    ("en", "cmn.afs", "menu.spr", 70, "menu_70_back", "暫停選單 Back", ""),
    ("en", "cmn.afs", "menu.spr", 71, "menu_71_select", "暫停選單 Select", ""),
    ("en", "cmn.afs", "menu.spr", 76, "menu_76_essence", "招式表 Essence", ""),
    ("en", "cmn.afs", "menu.spr", 77, "menu_77_essence_max", "招式表 Essence Max", ""),
    ("en", "cmn.afs", "menu.spr", 78, "menu_78_or", "招式表 or", ""),
    ("en", "cmn.afs", "menu.spr", 79, "menu_79_throw", "招式表 Throw", ""),
    ("en", "cmn.afs", "menu.spr", 96, "menu_96_max", "暫停選單 MAX", ""),

    # --- 街機／紅白機經典版（nr_*、arcade.spr、tomoe.spr）---
    ("en", "spr.afs", "nr_1.spr", 0, "nr_1_en", "經典版 1 盒繪（英文）", "nr_1"),
    ("jp", "spr.afs", "nr_1jp.spr", 0, "nr_1jp", "經典版 1 盒繪（日文）", "nr_1"),
    ("en", "spr.afs", "nr_2.spr", 0, "nr_2_en", "經典版 2 盒繪（英文）", "nr_2"),
    ("jp", "spr.afs", "nr_2jp.spr", 0, "nr_2jp", "經典版 2 盒繪（日文）", "nr_2"),
    ("en", "spr.afs", "nr_3.spr", 0, "nr_3_en", "經典版 3 盒繪（英文）", "nr_3"),
    ("jp", "spr.afs", "nr_3jp.spr", 0, "nr_3jp", "經典版 3 盒繪（日文）", "nr_3"),
    ("en", "spr.afs", "nr_ac.spr", 0, "nr_ac_en", "街機版盒繪（英文）", "nr_ac"),
    ("jp", "spr.afs", "nr_ac_jp.spr", 0, "nr_ac_jp", "街機版盒繪（日文）", "nr_ac"),
    ("jp", "spr.afs", "arcade.spr", 0, "arcade_00_poster_jp", "街機版海報（日文 忍者龍剣伝）", "arcade_poster"),
    ("en", "spr.afs", "arcade.spr", 1, "arcade_01_poster_en", "街機版海報（英文 NINJA GAIDEN）", "arcade_poster"),
    ("en", "spr.afs", "arcade.spr", 2, "arcade_02_title", "街機版標題 ARCADE NINJA GAIDEN", ""),
    ("en", "spr.afs", "arcade.spr", 3, "arcade_03_press_start", "街機版 PRESS START BUTTON", ""),
    ("en", "spr.afs", "arcade.spr", 4, "arcade_04_press_start_glow", "街機版 PRESS START BUTTON（光暈）", ""),
    ("en", "spr.afs", "tomoe.spr", 0, "tomoe_00_trilogy_logo", "經典三部曲標題 NINJA GAIDEN Trilogy", ""),
    ("en", "spr.afs", "tomoe.spr", 2, "tomoe_02_new_game", "經典版 NEW GAME", ""),
    ("en", "spr.afs", "tomoe.spr", 3, "tomoe_03_continue", "經典版 CONTINUE", ""),
    ("en", "spr.afs", "tomoe.spr", 10, "tomoe_10_ng1_en", "經典版 1 標誌（英文）", "tomoe_ng1"),
    ("en", "spr.afs", "tomoe.spr", 11, "tomoe_11_ng2_en", "經典版 2 標誌（英文）", "tomoe_ng2"),
    ("en", "spr.afs", "tomoe.spr", 12, "tomoe_12_ng3_en", "經典版 3 標誌（英文）", "tomoe_ng3"),
    ("jp", "spr.afs", "tomoe.spr", 17, "tomoe_17_ng1_jp", "經典版 1 標誌 忍者龍剣伝（日文）", "tomoe_ng1"),
    ("jp", "spr.afs", "tomoe.spr", 18, "tomoe_18_ng2_jp", "經典版 2 標誌 忍者龍剣伝II（日文）", "tomoe_ng2"),
    ("jp", "spr.afs", "tomoe.spr", 19, "tomoe_19_ng3_jp", "經典版 3 標誌 忍者龍剣伝III（日文）", "tomoe_ng3"),
    ("en", "spr.afs", "tomoe.spr", 21, "tomoe_21_game_select", "經典版 GAME SELECT / PRESS START", ""),
    ("en", "spr.afs", "tomoe.spr", 22, "tomoe_22_password", "經典版 PASS WORD", ""),
    ("en", "spr.afs", "tomoe.spr", 23, "tomoe_23_pw_hint_en", "經典版密碼提示（英文）", "tomoe_pw_hint"),
    ("jp", "spr.afs", "tomoe.spr", 24, "tomoe_24_pw_hint_jp", "經典版密碼提示（日文）", "tomoe_pw_hint"),
    ("en", "spr.afs", "tomoe.spr", 34, "tomoe_34_back", "經典版 BACK", ""),
    ("en", "spr.afs", "tomoe.spr", 35, "tomoe_35_banner_en", "經典版橫幅（英文）", "tomoe_banner"),
    ("jp", "spr.afs", "tomoe.spr", 36, "tomoe_36_banner_jp", "經典版橫幅（日文）", "tomoe_banner"),
    ("en", "spr.afs", "tomoe.spr", 37, "tomoe_37_return_hint_en", "經典版返回本篇提示（英文）", "tomoe_return_hint"),
    ("jp", "spr.afs", "tomoe.spr", 38, "tomoe_38_return_hint_jp", "經典版返回本篇提示（日文）", "tomoe_return_hint"),
]


_SWIZZLE_CACHE: dict[tuple[int, int], list[int]] = {}


def swizzle_table(w: int, h: int) -> list[int]:
    key = (w, h)
    if key in _SWIZZLE_CACHE:
        return _SWIZZLE_CACHE[key]
    tab = [0] * (w * h)
    for y in range(h):
        for x in range(w):
            o = bit = 0
            xx, yy, mw, mh = x, y, w, h
            while mw > 1 or mh > 1:
                if mw > 1:
                    o |= (xx & 1) << bit
                    xx >>= 1
                    mw >>= 1
                    bit += 1
                if mh > 1:
                    o |= (yy & 1) << bit
                    yy >>= 1
                    mh >>= 1
                    bit += 1
            tab[y * w + x] = o
    _SWIZZLE_CACHE[key] = tab
    return tab


def read_afs(path: str) -> tuple[list[tuple[int, str, bytes]], dict[str, bytes]]:
    with open(path, "rb") as f:
        data = f.read()
    assert data[:4] == b"AFS\0", f"不是 AFS 檔：{path}"
    n = struct.unpack_from("<I", data, 4)[0]
    ents = [struct.unpack_from("<II", data, 8 + 8 * i) for i in range(n)]
    doff = struct.unpack_from("<I", data, 8 + 8 * n)[0]
    items: list[tuple[int, str, bytes]] = []
    by_name: dict[str, bytes] = {}
    for i, (o, s) in enumerate(ents):
        nm = data[doff + 48 * i : doff + 48 * i + 32].rstrip(b"\0").decode("latin-1")
        blob = data[o : o + s]
        items.append((i, nm, blob))
        by_name[nm.lower()] = blob
    return items, by_name


def decode_spr(buf: bytes) -> list[tuple[int, Image.Image]]:
    assert buf[:4] == b"XPR0", "不是 XPR0 格式"
    _tot, hdr = struct.unpack_from("<II", buf, 4)
    o = 12
    seq = []
    while o < hdr:
        c = struct.unpack_from("<I", buf, o)[0]
        if c == 0xFFFFFFFF:
            break
        if c == 0x80000000:
            o += 8 + struct.unpack_from("<I", buf, o + 4)[0]
        elif (c & 0xFFFF00FF) == 0x00040001:
            data_off, _lock, fmt, _sz = struct.unpack_from("<IIII", buf, o + 4)
            cfmt = (fmt >> 8) & 0xFF
            w = 1 << ((fmt >> 20) & 0xF)
            h = 1 << ((fmt >> 24) & 0xF)
            seq.append(("T", data_off, cfmt, w, h))
            o += 20
        elif (c & 0xFFFF00FF) == 0x00830001:
            data_off = struct.unpack_from("<I", buf, o + 4)[0]
            seq.append(("P", data_off))
            o += 12
        else:
            raise ValueError(f"未知 XPR0 資源 {c:#x} @ {o:#x}")

    imgs: list[tuple[int, Image.Image]] = []
    i = 0
    while i < len(seq):
        _, data_off, cfmt, w, h = seq[i]
        base = hdr + data_off
        sw = swizzle_table(w, h)
        if cfmt == 0x0B:  # P8 swizzled
            pal_off = hdr + seq[i + 1][1]
            pal_rgba = [
                bytes((buf[pal_off + k * 4 + 2], buf[pal_off + k * 4 + 1], buf[pal_off + k * 4], buf[pal_off + k * 4 + 3]))
                for k in range(256)
            ]
            raw = buf[base : base + w * h]
            px = b"".join(pal_rgba[raw[s]] for s in sw)
            imgs.append((cfmt, Image.frombytes("RGBA", (w, h), px)))
            i += 2
        elif cfmt == 0x19:  # A8 swizzled（白字＋alpha 遮罩）
            raw = buf[base : base + w * h]
            px = b"".join(bytes((255, 255, 255, raw[s])) for s in sw)
            imgs.append((cfmt, Image.frombytes("RGBA", (w, h), px)))
            i += 1
        elif cfmt == 0x06:  # A8R8G8B8 swizzled
            raw = buf[base : base + w * h * 4]
            px = bytearray(w * h * 4)
            for idx_p, s in enumerate(sw):
                b0, g0, r0, a0 = raw[s * 4 : s * 4 + 4]
                px[idx_p * 4 : idx_p * 4 + 4] = bytes((r0, g0, b0, a0))
            imgs.append((cfmt, Image.frombytes("RGBA", (w, h), bytes(px))))
            i += 1
        else:
            raise ValueError(f"不支援的貼圖格式：{cfmt:#x}")
    return imgs


def main() -> None:
    for sub in ("en/maps", "jp/maps", "en/ui", "jp/ui"):
        os.makedirs(os.path.join(OUT_ROOT, sub), exist_ok=True)

    afs_items: dict[str, list[tuple[int, str, bytes]]] = {}
    afs_by_name: dict[str, dict[str, bytes]] = {}
    for afs_name in ("spr.afs", "demo.afs", "cmn.afs"):
        items, by_name = read_afs(os.path.join(GAME_FILES, afs_name))
        afs_items[afs_name] = items
        afs_by_name[afs_name] = by_name

    rows: list[list[object]] = []

    # 1. 解出 50 組地圖（英文＋日文）
    spr_list = afs_items["spr.afs"]
    for k in range(MAP_COUNT):
        num = k + 1
        _, en_nm, en_buf = spr_list[MAP_EN_START + k]
        _, jp_nm, jp_buf = spr_list[MAP_JP_START + k]
        en_out = f"en/maps/{num:02d}_{en_nm[:-4]}.png"
        jp_out = f"jp/maps/{num:02d}_{jp_nm[:-4]}.png"

        en_cfmt, en_im = decode_spr(en_buf)[0]
        jp_cfmt, jp_im = decode_spr(jp_buf)[0]
        en_im.save(os.path.join(OUT_ROOT, en_out))
        jp_im.save(os.path.join(OUT_ROOT, jp_out))

        rows.append(["en", "maps", en_out, "spr.afs", en_nm, 0, FMT_NAMES.get(en_cfmt, hex(en_cfmt)), en_im.width, en_im.height, f"地圖 #{num:02d}（英文）", jp_out])
        rows.append(["jp", "maps", jp_out, "spr.afs", jp_nm, 0, FMT_NAMES.get(jp_cfmt, hex(jp_cfmt)), jp_im.width, jp_im.height, f"地圖 #{num:02d}（日文）", en_out])

    # 2. 解出介面／標題／系統文字圖片
    spr_cache: dict[tuple[str, str], list[tuple[int, Image.Image]]] = {}
    pair_map: dict[str, dict[str, list[str]]] = {}
    ui_records = []
    for lang, afs_name, spr_name, tex_idx, stem, desc, pair_key in UI_SPECS:
        key = (afs_name, spr_name.lower())
        if key not in spr_cache:
            spr_cache[key] = decode_spr(afs_by_name[afs_name][spr_name.lower()])
        cfmt, im = spr_cache[key][tex_idx]
        rel_out = f"{lang}/ui/{stem}.png"
        im.save(os.path.join(OUT_ROOT, rel_out))
        if pair_key:
            pair_map.setdefault(pair_key, {}).setdefault(lang, []).append(rel_out)
        ui_records.append((lang, rel_out, afs_name, spr_name, tex_idx, FMT_NAMES.get(cfmt, hex(cfmt)), im.width, im.height, desc, pair_key))

    for lang, rel_out, afs_name, spr_name, tex_idx, fmt_s, w, h, desc, pair_key in ui_records:
        other = "jp" if lang == "en" else "en"
        paired = "; ".join(pair_map.get(pair_key, {}).get(other, [])) if pair_key else ""
        rows.append([lang, "ui", rel_out, afs_name, spr_name, tex_idx, fmt_s, w, h, desc, paired])

    index_path = os.path.join(OUT_ROOT, "index.csv")
    with open(index_path, "w", encoding="utf-8-sig", newline="") as f:
        w_csv = csv.writer(f)
        w_csv.writerow(["語系", "分類", "檔案路徑", "來源AFS", "SPR檔名", "貼圖索引", "格式", "寬", "高", "說明", "配對檔案"])
        w_csv.writerows(rows)

    en_maps = sum(1 for r in rows if r[0] == "en" and r[1] == "maps")
    jp_maps = sum(1 for r in rows if r[0] == "jp" and r[1] == "maps")
    en_ui = sum(1 for r in rows if r[0] == "en" and r[1] == "ui")
    jp_ui = sum(1 for r in rows if r[0] == "jp" and r[1] == "ui")
    print(f"解包完成：{OUT_ROOT}")
    print(f"  en/maps: {en_maps} 張 | jp/maps: {jp_maps} 張")
    print(f"  en/ui:   {en_ui} 張 | jp/ui:   {jp_ui} 張")
    print(f"  對照表：{index_path}（共 {len(rows)} 筆）")


if __name__ == "__main__":
    main()
