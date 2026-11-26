param(
    [string]$GameExeDir = "",
    [string]$GameDataDir = "",
    [string]$SaveDir = "",
    [switch]$Yes
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ScriptDir    = Split-Path -Parent $MyInvocation.MyCommand.Path
$KitRoot      = Split-Path -Parent $ScriptDir
$ManifestPath = Join-Path (Join-Path $KitRoot "patches") "manifest.json"

function Write-Info([string]$Msg) { Write-Host $Msg -ForegroundColor Cyan }
function Write-Ok([string]$Msg)   { Write-Host $Msg -ForegroundColor Green }
function Write-Warn([string]$Msg) { Write-Host $Msg -ForegroundColor Yellow }
function Write-Err([string]$Msg)  { Write-Host $Msg -ForegroundColor Red }

function Select-GameExeInteractive {
    try {
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $dlg = New-Object System.Windows.Forms.OpenFileDialog
        $dlg.Title = "請選擇 NinjaGaidenBlack.exe 以定位要還原的遊戲目錄"
        $dlg.Filter = "NinjaGaidenBlack.exe|NinjaGaidenBlack.exe|所有執行檔 (*.exe)|*.exe"
        $dlg.CheckFileExists = $true
        if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
            return (Split-Path -Parent $dlg.FileName)
        }
        return ""
    } catch {
        $p = Read-Host "請輸入包含 NinjaGaidenBlack.exe 的資料夾完整路徑"
        return $p.Trim('"').Trim()
    }
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Ninja Gaiden Black Recompiled 繁體中文化還原程式" -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Cyan

$running = Get-Process -Name "NinjaGaidenBlack" -ErrorAction SilentlyContinue
if ($running) {
    Write-Err "偵測到 NinjaGaidenBlack.exe 正在執行中，請先關閉遊戲再還原！"
    exit 1
}

# 嘗試尋找安裝紀錄 ngb_tchinese_installed.json
$receiptCandidates = @()
if ($SaveDir) { $receiptCandidates += (Join-Path $SaveDir "ngb_tchinese_installed.json") }
if ($GameExeDir) {
    $d = if (Test-Path -LiteralPath $GameExeDir -PathType Leaf) { Split-Path -Parent $GameExeDir } else { $GameExeDir }
    $receiptCandidates += (Join-Path $d "userdata\ngb_tchinese_installed.json")
}
if ($env:NGB_GAME_DIR) { $receiptCandidates += (Join-Path $env:NGB_GAME_DIR "userdata\ngb_tchinese_installed.json") }
$receiptCandidates += (Join-Path $KitRoot "userdata\ngb_tchinese_installed.json")
$parentDir = Split-Path -Parent $KitRoot
if ($parentDir) { $receiptCandidates += (Join-Path $parentDir "userdata\ngb_tchinese_installed.json") }
$receiptCandidates += "C:\XboxGames\NinjaGaidenBlack\userdata\ngb_tchinese_installed.json"
$receiptCandidates += (Join-Path $env:LOCALAPPDATA "NinjaGaidenBlack\ngb_tchinese_installed.json")

$receiptPath = ""
foreach ($c in $receiptCandidates) {
    if ($c -and (Test-Path -LiteralPath $c)) {
        $receiptPath = $c
        break
    }
}

$exeDir = $GameExeDir
$dataDir = $GameDataDir
$modsDir = ""
$launcherPath = ""
$shortcutPath = ""
$modsFiles = @()

if ($receiptPath) {
    $rec = Get-Content -LiteralPath $receiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if (-not $exeDir)  { $exeDir  = $rec.exe_dir }
    if (-not $dataDir) { $dataDir = $rec.game_data_dir }
    $modsDir      = $rec.mods_dir
    $launcherPath = $rec.launcher_path
    $shortcutPath = $rec.shortcut_path
    $modsFiles    = @($rec.mods_files)
    Write-Info "找到安裝紀錄：$receiptPath（版本 v$($rec.version)）"
} else {
    if (-not $exeDir -and -not $dataDir -and -not $Yes) {
        Write-Warn "未自動找到安裝紀錄，請選擇 NinjaGaidenBlack.exe..."
        $exeDir = Select-GameExeInteractive
    }
    if ($exeDir -and (Test-Path -LiteralPath $exeDir -PathType Leaf)) {
        $exeDir = Split-Path -Parent $exeDir
    }
    $resolvedSave = $SaveDir
    if (-not $resolvedSave) {
        if ($exeDir -and (Test-Path -LiteralPath (Join-Path $exeDir "portable.txt"))) {
            $resolvedSave = Join-Path $exeDir "userdata"
        } else {
            $resolvedSave = Join-Path $env:LOCALAPPDATA "NinjaGaidenBlack"
        }
    }
    $modsDir = Join-Path $resolvedSave "mods"
    if (-not $dataDir) { $dataDir = Join-Path $resolvedSave "game" }
    if ($exeDir) { $launcherPath = Join-Path $exeDir "Play_NGB_TChinese.bat" }
    if (Test-Path -LiteralPath $ManifestPath) {
        $m = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
        $modsFiles = @($m.files | Where-Object { $_.target -eq "mods" } | ForEach-Object { $_.file })
    }
}

if (-not $dataDir -and -not $modsDir) {
    Write-Err "無法定位要還原的遊戲目錄。"
    exit 1
}

Write-Host "將還原以下位置：" -ForegroundColor White
Write-Host "  遊戲資料夾 : $dataDir（還原 default.xbe.ngb_orig -> default.xbe）"
Write-Host "  Mods 目錄  : $modsDir（僅移除本中文化模組的 $($modsFiles.Count) 個 .afs，不動其他 Mod）"
if ($launcherPath) { Write-Host "  啟動器     : $launcherPath" }
Write-Host ""

if (-not $Yes) {
    $ans = Read-Host "確認移除繁體中文化並還原原版？[Y/n]"
    if ($ans -and $ans -notmatch '^[Yy]') {
        Write-Warn "已取消還原。"
        exit 0
    }
}

# 1. 還原 default.xbe
if ($dataDir) {
    $xbePath = Join-Path $dataDir "default.xbe"
    $bakPath = $xbePath + ".ngb_orig"
    if (Test-Path -LiteralPath $bakPath) {
        Move-Item -LiteralPath $bakPath -Destination $xbePath -Force
        Write-Ok "已還原原版：$xbePath"
    } else {
        Write-Warn "未找到備份檔 $bakPath（可能已還原過）。"
    }
}

# 2. 僅移除本模組的 27 個 .afs
$removedCount = 0
if ($modsDir -and (Test-Path -LiteralPath $modsDir)) {
    foreach ($fn in $modsFiles) {
        $p = Join-Path $modsDir $fn
        if (Test-Path -LiteralPath $p) {
            Remove-Item -LiteralPath $p -Force
            $removedCount++
        }
    }
    Write-Ok "已自 mods\ 移除 $removedCount 個中文化 .afs 檔案（其他第三方 Mod 皆保留未動）。"
}

# 3. 移除啟動器、桌面捷徑與安裝紀錄
if ($launcherPath -and (Test-Path -LiteralPath $launcherPath)) {
    Remove-Item -LiteralPath $launcherPath -Force
    Write-Ok "已移除啟動器：$launcherPath"
}
if ($shortcutPath -and (Test-Path -LiteralPath $shortcutPath)) {
    Remove-Item -LiteralPath $shortcutPath -Force
    Write-Ok "已移除桌面捷徑：$shortcutPath"
}
if ($receiptPath -and (Test-Path -LiteralPath $receiptPath)) {
    Remove-Item -LiteralPath $receiptPath -Force
}

Write-Host ""
Write-Ok "還原完成！現在可直接執行 NinjaGaidenBlack.exe 回到原版（ngbrecomp 會自動將快取還原為原版）。"
Write-Host "提示：如需將遊戲文字語言改回英文，可在遊戲內 OPTIONS > Language 或 settings.ini 調整。" -ForegroundColor Yellow
