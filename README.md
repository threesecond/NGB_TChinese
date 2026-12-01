# Ninja Gaiden Black Recompiled（ngbrecomp）繁體中文化模組

> **Traditional Chinese (繁體中文) Localization Mod for [Ninja Gaiden Black Recompiled (`ngbrecomp`)](https://github.com/gamboozino/ngbrecomp)**
>
> - **純繁體中文化**：不含任何角色服裝、模型或外觀 Mod，可與其他第三方 Mod 相容共存。
> - **純差異補丁格式（`NGBP v1`，約 5.3 MB）**：不含任何原版遊戲檔案、貼圖、音訊或 Xbox 程式碼。
> - **跨平台與預設繪圖器支援**：支援 Windows（可攜模式／標準模式）與 Linux／Steam Deck，適用預設 `d3d` 與 `xemu` 繪圖器。

### 檔案下載
> **[前往 Releases 頁面下載最新版安裝包（`NGBrecomp_TChinese_v*.zip`）](https://github.com/threesecond/NGB_TChinese/releases/latest)**
>
> 一般玩家請直接從 Releases 下載打包好的安裝壓縮檔（內含一鍵安裝／還原腳本與差異補丁），**無須**下載本頁原始碼（`Code → Download ZIP`）。

---

## 實機畫面預覽

### 主選單難度、存讀檔與即時演算過場字幕
![主選單難度、存讀檔與即時演算過場字幕](screenshots/showcase_01_menu_story.jpg)

### 武器、飛行道具、手環、忍法與道具說明
![武器、飛行道具、手環、忍法與道具說明](screenshots/showcase_02_weapons_items.jpg)

### 武器招式表（龍劍／雙節棍／大刀茶毘羅比呂）
![武器招式表](screenshots/showcase_03_techniques.jpg)

### 秘傳書、苦無信件與全遊戲繁中地圖
![秘傳書、苦無信件與全遊戲繁中地圖](screenshots/showcase_04_docs_maps.jpg)

### 全 27 張繁體中文字表貼圖總覽（16×16 點陣 / 每張 256 格）
![全 27 張繁體中文字表貼圖總覽](screenshots/font_atlas_overview.png)

> 單張 256×256 原始字表貼圖（共 27 張，含常駐表 0／表 1 與各場景／關卡分表）收錄於 [`screenshots/font_atlases/`](screenshots/font_atlases/)。

---

## 繁體中文化範圍

本模組透過取代原版遊戲日文模式下的字表、文字資料與貼圖（完全不改動 `NinjaGaidenBlack.exe`），涵蓋以下項目：

| 類別 | 涵蓋內容 | 數量 |
| :--- | :--- | :--- |
| **主文字表與系統提示** | 道具／武器／忍法名稱與說明、村正商店對話與提示、魔神文獻與秘傳書、苦無提示、存讀檔與選項說明、任務目標標語、預錄影片字幕、古書 5 篇（創世記／邪神記／龍神記／魔神記／未來記） | 1,003 筆（含 `default.xbe` 表外硬編碼 12 筆） |
| **武器招式表** | 全 11 把武器招式名稱與出招條件 | 140 招 |
| **場景互動文字（`.sty`）** | 全 17 個關卡封裝檔的場內調查、機關提示、日記、地點橫幅與場景任務目標 | 388 筆（共 6,742 處） |
| **即時演算過場字幕（`.rtm`）** | 全 12 個過場封裝檔／30 個腳本檔的劇情對話字幕 | 228 筆（共 279 處） |
| **開章大字標題貼圖** | 第 1～16 章開頭章節大字標題（含柔焦發光遮罩 `cpstart.spr`） | 16 章 |
| **全遊戲地圖圖片** | 全 50 張探索地圖與維戈爾帝都導覽圖，採霞鶩文楷 TC 微斜手寫風格重繪 | 50 張（238 筆地名標註） |
| **開機警告畫面** | 開機「暴力・恐怖表現警告」圖片（`violence.spr`） | 1 張 |

### 保留原文的項目
- **主選單／選項名稱／任務選單名稱等英文單字節精靈字型**：原版遊戲在日文模式下亦使用單字節英文精靈字型，未修改主程式無法顯示雙位元組中文。
- **NGBrecomp 內建介面**（`RECOMP SETTINGS`、啟動設定畫面、快捷選單）：內建於 `NinjaGaidenBlack.exe`，維持英文。
- **經典版 NES／街機版忍者龍劍傳**（`NinjaTrilogy`／`NinjaTomoe`）：刻意保留原文。
- **語音語言**：文字與語音分開設定，套用繁體中文字幕後仍可於遊戲內自由切換英語或日語語音。

---

## 安裝前準備

1. **原版遊戲**：須已自行備妥 **Ninja Gaiden Black 美版零售版（NTSC-U，Title ID `5443000D`）**，並已執行過至少一次 `NinjaGaidenBlack.exe` 完成光碟匯入（同時支援標準 Redump 與 media-patched 美版光碟）。
2. **NGBrecomp 版本**：需 **0.9.57 以上**（支援 `mods/` 機制；實機驗證版本為 **0.9.73**）。
3. **關閉遊戲**：安裝或還原前請務必先關閉遊戲。

---

## 安裝方式

請至 **[Releases 頁面](https://github.com/threesecond/NGB_TChinese/releases/latest)** 下載最新版的 `NGBrecomp_TChinese_v*.zip`（切勿下載原始碼壓縮包）。

### Windows（無須安裝 Python 或額外工具）

1. 將發布包解壓縮至任意資料夾（或直接解壓在 `NinjaGaidenBlack.exe` 同層目錄）。
2. 雙擊執行 **`install.bat`**。
3. 安裝程式會自動偵測安裝模式（可攜模式 `portable.txt` 或標準安裝模式）；若未偵測到，會彈出視窗請您選取 `NinjaGaidenBlack.exe`。
4. 確認路徑後輸入 `Y` 開始安裝（自動執行原檔與成品 SHA-256 雙重校驗，約 5～15 秒完成）。
5. **啟動遊戲**：請改為雙擊遊戲目錄下新產生的 **`Play_NGB_TChinese.bat`**（或選配建立的桌面捷徑）。
6. 進入遊戲後若過場未顯示字幕，請至 `OPTIONS` → `Language` 確認：
   - `Text and Subtitles` = `Japanese`（安裝程式已自動於 `settings.ini` 設定）
   - `Subtitles` = `On`

### Linux / Steam Deck（使用系統內建 Python 3）

1. 解壓縮發布包並在終端機執行：
   ```bash
   chmod +x install.sh uninstall.sh
   ./install.sh
   ```
   若使用可攜模式或自訂路徑，可加上 `--app-dir`：
   ```bash
   ./install.sh --app-dir /path/to/NinjaGaidenBlack
   ```
2. **啟動遊戲**：
   - **桌面模式**：執行主程式目錄下產生的 `./play_ngb_tchinese.sh`。
   - **Steam Deck Game Mode**：在 Steam 的非 Steam 遊戲項目 → 內容 → **啟動選項** 填入：
     ```bash
     NGB_ANY_XBE=1 %command%
     ```
     （若原本已設定 `APPIMAGE_EXTRACT_AND_RUN=1`，請合併為 `NGB_ANY_XBE=1 APPIMAGE_EXTRACT_AND_RUN=1 %command%`。）

### 還原與移除

- **Windows**：關閉遊戲後雙擊 **`uninstall.bat`**。
- **Linux / Steam Deck**：關閉遊戲後執行 **`./uninstall.sh`**。

還原程式會將 `default.xbe.ngb_orig` 還原回 `default.xbe`，並**僅移除本中文化模組安裝的 27 個 `.afs`**，不影響其他第三方 Mod。

---

## 技術說明：安裝程式會修改哪些檔案？

| 目標位置 | 檔案 | 說明 |
| :--- | :--- | :--- |
| `<存檔目錄>/mods/` | 27 個 `.afs`（`spr.afs`、`demo.afs`、17 個 `*_cmn.afs`、8 個過場 AFS） | 透過 `ngbrecomp` 官方 `mods/` 機制載入，**不改動原版 `game/*.afs`**，也不觸碰 `chr_*.afs` 與 `textures/`。 |
| `<遊戲資料夾>/default.xbe` | `default.xbe`（原檔備份為 `default.xbe.ngb_orig`） | `ngbrecomp` 啟動時直接讀取 `game/default.xbe` 不經 `mods/`。安裝程式會先備份原檔，僅修補 `.rdata` 內的文字資料（約 17 KB，不動 `.text` 程式碼）。 |
| `<設定目錄>/settings.ini` | `text_language = japanese` | 本模組覆寫日文欄，0.9.71 起預設文字語言改為跟隨系統語言，故自動設為 `japanese`。 |
| `<主程式目錄>/` | `Play_NGB_TChinese.bat`（Linux 為 `play_ngb_tchinese.sh`） | `ngbrecomp` 每次啟動會驗證 `default.xbe` 各區段雜湊，啟動器僅設定 `NGB_ANY_XBE=1` 略過該檢查。 |

---

## 常見問題（FAQ）

**Q：直接執行 `NinjaGaidenBlack.exe` 跳出「The installed game is not the retail USA Ninja Gaiden Black (NTSC)...」？**  
A：因為 `default.xbe` 的 `.rdata` 文字區段已寫入繁體中文，導致啟動雜湊比對不同。請改用 `Play_NGB_TChinese.bat` 啟動，或自行設定環境變數 `NGB_ANY_XBE=1`。

**Q：進遊戲後還是英文，沒有變成繁體中文？**  
A：請確認 `settings.ini` 內為 `text_language = japanese`，且未在遊戲內 `OPTIONS → Language → Text and Subtitles` 被切回 English。

**Q：安裝時顯示「原檔 SHA-256 不符」？**  
A：本模組僅支援美版零售版（NTSC-U，Title ID `5443000D`）的未修改原檔。若先前曾手動改過 `game/` 內檔案，請重新從原版 ISO 匯入後再安裝。

**Q：為什麼高解析度渲染下，文字仍偏點陣感？**  
A：原版日文字表貼圖固定為 16×16 像素點陣格。本模組採純資料路線、未改寫 `ngbrecomp` 繪圖引擎，因此解析度受原版規格限制。

---

## 專案結構與自行建置（開發者）

```text
.
├── README.md                              # 本文件
├── screenshots/                           # 3×3 實機展示圖與全 27 張繁中字表貼圖（font_atlases/）
├── translation/
│   ├── ngb_zh_tw_translation.xlsx         # 繁體中文翻譯稿工作檔（翻譯稿／術語表／說明）
│   ├── text_table.csv                     # 翻譯稿 CSV（共 2,035 筆）
│   ├── glossary.csv                       # 統一術語表 CSV
│   ├── map_labels.json                    # 50 張地圖共 238 筆標註座標、擦除框與譯名設定
│   └── map_labels.csv                     # 地圖標註對照表
├── release_kit/                           # 發布包模板（Windows／Linux 安裝與還原腳本、授權）
└── tools/
    ├── extract_text.py                    # 自原版遊戲擷取文字至 CSV／xlsx
    ├── extract_images.py                  # 自原版遊戲解出英／日文地圖與介面原圖
    ├── apply_glossary.py                  # 套用術語表與檢查譯文一致性
    ├── build_maps.py                      # 50 張繁中地圖重繪與 P8 封裝工具
    ├── deploy.py                          # 完整部署工具（字表擴容、文字寫回、地圖與貼圖封裝）
    ├── deploy_poc.py                      # 共用底層函式庫（XBE／AFS／jpfont.map／P8 編碼）
    ├── build_release.py                   # 產生 NGBP v1 純差異補丁並打包發布用 ZIP
    └── shot.ps1                           # Windows 實機視窗連拍截圖工具
```

### 自行重新建置環境需求
1. 安裝 [uv](https://docs.astral.sh/uv/)（所有 Python 工具均附 PEP 723 inline metadata，直接 `uv run --script` 執行即可）。
2. 建立 `_fonts/` 目錄並放入以下兩套開源字型（SIL OFL 1.1）：
   - `NotoSansCJKtc-Bold.otf`（[Noto CJK](https://github.com/notofonts/noto-cjk)）
   - `LXGWWenKaiTC-Medium.ttf`（[LXGW WenKai TC](https://github.com/lxgw/LxgwWenKaiTC)）
3. 設定環境變數 `NGB_GAME_DIR` 指向已匯入原版光碟的遊戲資料夾（預設 `C:\XboxGames\NinjaGaidenBlack`），即可執行建置：
   ```powershell
   uv run --script tools/build_maps.py          # 重繪 50 張繁中地圖（需先用 extract_images.py 解出原圖）
   uv run --script tools/deploy.py              # 完整部署至本機遊戲目錄
   uv run --script tools/build_release.py       # 打包純差異補丁發布包至 release/
   ```

---

## 授權與聲明

- **本專案程式碼、工具與翻譯稿**：採用 **[MIT License](LICENSE)** 授權。
- **思源黑體繁中（Noto Sans CJK TC Bold）**：遊戲字表與開章標題貼圖繪製用，依 **SIL Open Font License 1.1** 授權。
- **霞鶩文楷 TC（LXGW WenKai TC Medium）**：50 張地圖地名標註重繪用，依 **SIL Open Font License 1.1** 授權。
- 完整字型授權條款見 [`release_kit/licenses/FONTS_OFL_1.1.txt`](release_kit/licenses/FONTS_OFL_1.1.txt)。
- 感謝 [gamboozino/ngbrecomp](https://github.com/gamboozino/ngbrecomp)、[sp00nznet/xboxrecomp](https://github.com/sp00nznet/xboxrecomp) 以及原版 *Ninja Gaiden Black* 開發團隊 Team Ninja。

*Ninja Gaiden* 為 Koei Tecmo 之註冊商標。本專案為非官方社群繁體中文化補丁，與 Koei Tecmo、Team Ninja 或 ngbrecomp 開發團隊無關。
