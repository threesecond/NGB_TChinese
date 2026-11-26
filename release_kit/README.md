# Ninja Gaiden Black Recompiled（ngbrecomp）繁體中文化模組

> **Traditional Chinese (繁體中文) Localization Mod for [Ninja Gaiden Black Recompiled (`ngbrecomp`)](https://github.com/gamboozino/ngbrecomp)**  
> **本發布包僅包含繁體中文化（不含任何角色服裝、外觀或模型 Mod）**；採純差異補丁格式（約 5.3 MB），不含任何原版遊戲資產或可執行檔；支援 Windows（可攜模式／標準模式）與 Linux／Steam Deck，適用預設 `d3d` 繪圖器並與其他第三方 Mod 相容共存。

---

## 一、繁體中文化範圍

本模組透過取代原版遊戲的日文字表與文字資料（不更動 `NinjaGaidenBlack.exe` 執行檔），涵蓋以下全部可替換項目：

| 類別 | 涵蓋內容 | 數量 |
| :--- | :--- | :--- |
| **主文字表與系統提示** | 道具／武器／忍法名稱與說明、村正商店對話與介面提示、魔神文獻與秘傳書、苦無操作提示、存讀檔與選項說明、任務目標標語、預錄影片字幕、古書 5 篇（創世記／邪神記／龍神記／魔神記／未來記） | 1,003 筆（含 `default.xbe` 表外硬編碼 12 筆） |
| **武器招式表** | 全 11 把武器招式名稱與出招條件 | 140 招 |
| **場景互動文字（`.sty`）** | 全 17 個關卡封裝檔的場內調查、機關提示、日記、地點橫幅與場景任務目標 | 383 筆（共 6,668 處） |
| **即時演算過場字幕（`.rtm`）** | 全 12 個過場封裝檔／30 個腳本檔的劇情對話字幕 | 228 筆（共 279 處） |
| **開章大字標題貼圖** | 第 1～16 章開頭章節大字標題（含柔焦發光遮罩 `cpstart.spr`） | 16 章 |
| **全遊戲地圖圖片** | 全 50 張探索地圖與維戈爾帝都導覽圖，採霞鶩文楷 TC 微斜手寫風格重繪 | 50 張（238 筆地名標註） |
| **開機警告畫面** | 開機「暴力・恐怖表現警告」圖片（`violence.spr`） | 1 張 |

### 保留原文的項目（架構限制或刻意保留）

- **主選單／選項名稱／任務選單名稱等英文單字節精靈字型**：原版遊戲在日文模式下此處同樣使用單字節英文精靈字型，未修改主程式無法顯示雙位元組中文。
- **NGBrecomp 內建介面**（`RECOMP SETTINGS`、啟動設定畫面、快捷選單）：內建於 `NinjaGaidenBlack.exe`，維持英文。
- **經典版 NES／街機版忍者龍劍傳**（`NinjaTrilogy`／`NinjaTomoe`）：刻意保留原文。
- **語音語言**：文字與語音分開設定，套用繁體中文字幕後仍可在遊戲內自由切換英語或日語語音。

---

## 二、使用前準備與相容性

1. **原版遊戲需求**：須已自行備妥 **Ninja Gaiden Black 美版零售版（NTSC-U，Title ID `5443000D`）** 並已執行過至少一次 `NinjaGaidenBlack.exe` 完成光碟匯入（同時支援標準 Redump 與 media-patched 美版光碟）。
2. **NGBrecomp 版本**：需 **0.9.57 以上**（支援 `mods/` 資料夾；實機驗證版本為 **0.9.73**）。
3. **繪圖器支援**：預設 **`d3d` 繪圖器**與 `xemu` 繪圖器皆可正常顯示繁體中文，無須強制切換繪圖器。
4. **獨立性與其他 Mod 相容性**：本發布包**僅含繁體中文化，不含任何服裝／模型／角色貼圖 Mod**。在 `mods/` 下僅寫入 `spr.afs`、`demo.afs`、17 個 `*_cmn.afs` 與 8 個過場 AFS，不碰角色檔案 `chr_*.afs` 與 `textures/`，可與其他第三方角色／材質 Mod 共存。
5. **版權聲明**：本壓縮包僅包含本專案自製的差異補丁（`NGBP v1` 格式），**不含任何原版遊戲檔案、貼圖、音訊或 Xbox 程式碼**。安裝程式會驗證您本機既有的原版遊戲檔案雜湊值，再於本機套用補丁產生模組檔案。

---

## 三、安裝方式

> 安裝與還原前，請先**關閉遊戲**。

### Windows（無須安裝 Python 或任何額外工具）

1. 將本壓縮包解壓縮至任意資料夾（亦可直接解壓在 `NinjaGaidenBlack.exe` 同層目錄）。
2. 雙擊執行 **`install.bat`**。
3. 安裝程式會自動偵測您的安裝模式：
   - **可攜模式**（有 `portable.txt`）：自動寫入 `userdata\mods\` 與 `userdata\settings.ini`。
   - **標準安裝模式**：自動寫入 `%LOCALAPPDATA%\NinjaGaidenBlack\mods\` 與 `%APPDATA%\NinjaGaidenBlack\settings.ini`。
   - 若未自動偵測到，會跳出視窗請您選擇 `NinjaGaidenBlack.exe`。
4. 確認路徑後按 `Y` 開始安裝（會自動進行原檔與成品 SHA-256 雙重校驗，約 5～15 秒完成）。
5. **啟動遊戲**：請改為雙擊遊戲目錄下新產生的 **`Play_NGB_TChinese.bat`**（或選配建立的桌面捷徑）。
   - **注意**：不可直接雙擊 `NinjaGaidenBlack.exe`，原因見下方「四、技術說明」。
6. 進入遊戲後，如劇情字幕未顯示，請至 `OPTIONS` → `Language` 確認：
   - `Text and Subtitles` = `Japanese`（安裝程式已自動於 `settings.ini` 設定）
   - `Subtitles` = `On`

### Linux / Steam Deck

（系統內建 Python 3 即可，無須安裝額外套件）

1. 解壓縮本壓縮包，在終端機進入解壓資料夾執行：
   ```bash
   chmod +x install.sh uninstall.sh
   ./install.sh
   ```
   - 若使用可攜模式（`portable.txt` 與 AppImage 同目錄）或自訂路徑，可指定參數：
     ```bash
     ./install.sh --app-dir /path/to/NinjaGaidenBlack
     ```
2. **啟動遊戲**：
   - **桌面模式**：執行主程式目錄下產生的 `./play_ngb_tchinese.sh`。
   - **Steam Deck Game Mode**：在 Steam 內找到非 Steam 遊戲項目 → 內容 → **啟動選項**，填入：
     ```bash
     NGB_ANY_XBE=1 %command%
     ```
     （若您原本已依官方說明設定 `APPIMAGE_EXTRACT_AND_RUN=1`，請合併為 `NGB_ANY_XBE=1 APPIMAGE_EXTRACT_AND_RUN=1 %command%`。）

---

## 四、技術說明：安裝程式修改了哪些檔案？

本模組盡可能遵循 `ngbrecomp` 的非破壞性 `mods/` 機制，僅在架構限制處修改必要檔案：

| 目標位置 | 檔案 | 說明 |
| :--- | :--- | :--- |
| `<存檔目錄>/mods/` | 27 個 `.afs`（`spr.afs`、`demo.afs`、17 個 `*_cmn.afs`、8 個過場 AFS） | 透過官方 `mods/` 機制載入，**完全不改動原版 `game/*.afs`**。移除後 `ngbrecomp` 會自動透過 `mods-cache.txt` 將快取還原為原版。 |
| `<遊戲資料夾>/default.xbe` | `default.xbe`（原檔備份為 `default.xbe.ngb_orig`） | `ngbrecomp` 啟動時直接讀取 `game/default.xbe`，不經過 `mods/` 攔截層。安裝程式會先備份原檔，再僅修補 `.rdata` 內的文字資料（約 17 KB，完全不動 `.text` 程式碼）。 |
| `<設定目錄>/settings.ini` | `text_language = japanese` | 本模組覆寫日文欄，0.9.71 起預設文字語言改為跟隨系統語言，故自動設為 `japanese`。 |
| `<主程式目錄>/` | `Play_NGB_TChinese.bat`（Linux 為 `play_ngb_tchinese.sh`） | `ngbrecomp` 每次啟動都會檢查 `default.xbe` 各區段雜湊（含 `.rdata`）；啟動器僅自動設定環境變數 `NGB_ANY_XBE=1` 以略過該檢查，其餘行為與原版完全一致。 |

---

## 五、還原與移除

- **Windows**：關閉遊戲後雙擊 **`uninstall.bat`**。
- **Linux / Steam Deck**：關閉遊戲後執行 **`./uninstall.sh`**。

還原程式會自動：
1. 將 `default.xbe.ngb_orig` 還原回 `default.xbe`。
2. **僅移除本中文化模組安裝的 27 個 `.afs`**，保留您安裝的其他第三方 Mod。
3. 移除產生的啟動器與安裝紀錄。還原後即可直接啟動原版 `NinjaGaidenBlack.exe`。

---

## 六、常見問題（FAQ）

**Q：直接執行 `NinjaGaidenBlack.exe` 跳出「The installed game is not the retail USA Ninja Gaiden Black (NTSC) this build was made from.」？**  
A：這是因為 `default.xbe` 的 `.rdata` 文字區段已寫入繁體中文，導致啟動雜湊比對不同。請改用 `Play_NGB_TChinese.bat` 啟動，或自行加上環境變數 `NGB_ANY_XBE=1`。

**Q：進遊戲後還是英文，沒有變成繁體中文？**  
A：請確認 `settings.ini` 內為 `text_language = japanese`（且未在遊戲內 `OPTIONS → Language → Text and Subtitles` 被改回 English）。

**Q：安裝時顯示「原檔 SHA-256 不符」？**  
A：本模組僅支援美版零售版（NTSC-U，Title ID `5443000D`）的未修改原檔。若您先前曾手動修改過 `game/` 內檔案，請重新從原版 ISO 匯入後再執行安裝。若您先前已安裝過舊版繁中模組且 `default.xbe.ngb_orig` 仍在，安裝程式會自動以該備份為來源直接升級。

**Q：為什麼 4K／高倍率渲染下，遊戲文字看起來仍偏點陣感？**  
A：原版遊戲的日文字表貼圖固定為 16×16 像素點陣格。本模組為純資料路線，未改寫 `ngbrecomp` 繪圖引擎，因此文字解析度受原版字表規格限制。

---

## 七、字型授權與致謝

- **思源黑體繁中（Noto Sans CJK TC Bold）**：遊戲字表與開章標題貼圖繪製用，依 **SIL Open Font License 1.1** 授權。
- **霞鶩文楷 TC（LXGW WenKai TC Medium）**：50 張地圖地名標註重繪用，依 **SIL Open Font License 1.1** 授權。
- 完整字型授權條款見本包內 `licenses/FONTS_OFL_1.1.txt`。
- 感謝 [gamboozino/ngbrecomp](https://github.com/gamboozino/ngbrecomp)、[sp00nznet/xboxrecomp](https://github.com/sp00nznet/xboxrecomp) 以及原版 *Ninja Gaiden Black* 開發團隊 Team Ninja。

*Ninja Gaiden* 為 Koei Tecmo 之註冊商標。本模組為非官方社群翻譯補丁，與 Koei Tecmo、Team Ninja 或 ngbrecomp 開發者無關。
