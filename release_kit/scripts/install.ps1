param(
    [string]$GameExeDir = "",
    [string]$GameDataDir = "",
    [string]$SaveDir = "",
    [string]$ConfigDir = "",
    [switch]$Yes,
    [switch]$NoShortcut,
    [switch]$CreateShortcut
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$KitRoot   = Split-Path -Parent $ScriptDir
$PatchDir  = Join-Path $KitRoot "patches"
$ManifestPath = Join-Path $PatchDir "manifest.json"

function Write-Info([string]$Msg) { Write-Host $Msg -ForegroundColor Cyan }
function Write-Ok([string]$Msg)   { Write-Host $Msg -ForegroundColor Green }
function Write-Warn([string]$Msg) { Write-Host $Msg -ForegroundColor Yellow }
function Write-Err([string]$Msg)  { Write-Host $Msg -ForegroundColor Red }

function Get-BytesSha256([byte[]]$Data) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hash = $sha.ComputeHash($Data)
        return ([System.BitConverter]::ToString($hash)).Replace("-", "").ToLowerInvariant()
    } finally {
        $sha.Dispose()
    }
}

function Get-SliceSha256([byte[]]$Data, [int]$Offset, [int]$Count) {
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hash = $sha.ComputeHash($Data, $Offset, $Count)
        return ([System.BitConverter]::ToString($hash)).Replace("-", "").ToLowerInvariant()
    } finally {
        $sha.Dispose()
    }
}

function Read-GzipBytes([string]$Path) {
    $fs = [System.IO.File]::OpenRead($Path)
    try {
        $gz = New-Object System.IO.Compression.GZipStream($fs, [System.IO.Compression.CompressionMode]::Decompress)
        try {
            $ms = New-Object System.IO.MemoryStream
            try {
                $gz.CopyTo($ms)
                return $ms.ToArray()
            } finally {
                $ms.Dispose()
            }
        } finally {
            $gz.Dispose()
        }
    } finally {
        $fs.Dispose()
    }
}

function Apply-NgbPatch([byte[]]$OrigBytes, [byte[]]$PatchBytes, [int]$OffsetShift) {
    if ($PatchBytes.Length -lt 16) {
        throw "補丁檔案過短（損毀）。"
    }
    if ($PatchBytes[0] -ne 0x4E -or $PatchBytes[1] -ne 0x47 -or $PatchBytes[2] -ne 0x42 -or $PatchBytes[3] -ne 0x50) {
        throw "無效的 NGBP 補丁檔頭。"
    }
    $ver      = [System.BitConverter]::ToUInt32($PatchBytes, 4)
    $fsize    = [System.BitConverter]::ToUInt32($PatchBytes, 8)
    $runCount = [System.BitConverter]::ToUInt32($PatchBytes, 12)
    if ($ver -ne 1) {
        throw "不支援的 NGBP 補丁版本：$ver"
    }
    if ($OffsetShift -eq 0 -and $OrigBytes.Length -ne $fsize) {
        throw "原檔大小不符（實際 $($OrigBytes.Length) bytes，預期 $fsize bytes）。"
    }
    $out = New-Object byte[] $OrigBytes.Length
    [System.Buffer]::BlockCopy($OrigBytes, 0, $out, 0, $OrigBytes.Length)

    $pos = 16
    for ($i = 0; $i -lt $runCount; $i++) {
        $off = [System.BitConverter]::ToInt32($PatchBytes, $pos)
        $len = [System.BitConverter]::ToInt32($PatchBytes, $pos + 4)
        $pos += 8
        [System.Buffer]::BlockCopy($PatchBytes, $pos, $out, $off + $OffsetShift, $len)
        $pos += $len
    }
    if ($pos -ne $PatchBytes.Length) {
        throw "補丁解析未對齊結尾（$pos != $($PatchBytes.Length)）。"
    }
    return ,$out
}

function Get-XbeRdataInfo([byte[]]$XbeBytes) {
    if ($XbeBytes.Length -lt 0x180) { return $null }
    if ($XbeBytes[0] -ne 0x58 -or $XbeBytes[1] -ne 0x42 -or $XbeBytes[2] -ne 0x45 -or $XbeBytes[3] -ne 0x48) { return $null }
    $base = [System.BitConverter]::ToUInt32($XbeBytes, 0x104)
    $nsec = [System.BitConverter]::ToUInt32($XbeBytes, 0x11C)
    $hdr  = [System.BitConverter]::ToUInt32($XbeBytes, 0x120)
    if ($nsec -ne 16) { return $null }
    $tableOff = [int]($hdr - $base)
    $secOff = $tableOff + 9 * 56
    if ($secOff + 24 -gt $XbeBytes.Length) { return $null }
    $raw   = [int][System.BitConverter]::ToUInt32($XbeBytes, $secOff + 12)
    $rsize = [int][System.BitConverter]::ToUInt32($XbeBytes, $secOff + 16)
    if ($raw -lt 0 -or $rsize -le 0 -or ($raw + $rsize) -gt $XbeBytes.Length) { return $null }
    return @{ Raw = $raw; Size = $rsize }
}

function Select-GameExeInteractive {
    try {
        Add-Type -AssemblyName System.Windows.Forms | Out-Null
        $dlg = New-Object System.Windows.Forms.OpenFileDialog
        $dlg.Title = "請選擇 NinjaGaidenBlack.exe（NGBrecomp 主程式）"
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

function Resolve-Layout([string]$ExeDirInput, [string]$DataDirInput, [string]$SaveDirInput, [string]$ConfigDirInput) {
    $exeDir = $ExeDirInput
    if ($exeDir -and (Test-Path -LiteralPath $exeDir -PathType Leaf)) {
        $exeDir = Split-Path -Parent $exeDir
    }

    if (-not $exeDir -and -not $DataDirInput) {
        $candidates = @()
        if ($env:NGB_GAME_DIR) { $candidates += $env:NGB_GAME_DIR }
        $candidates += $KitRoot
        $parentDir = Split-Path -Parent $KitRoot
        if ($parentDir) { $candidates += $parentDir }
        $candidates += "C:\XboxGames\NinjaGaidenBlack"
        $candidates += (Join-Path $env:USERPROFILE "Games\NinjaGaidenBlack")

        foreach ($c in $candidates) {
            if ($c -and (Test-Path -LiteralPath (Join-Path $c "NinjaGaidenBlack.exe"))) {
                $exeDir = (Resolve-Path -LiteralPath $c).Path
                break
            }
        }
    }

    $mode = "Standard"
    $saveDir = $SaveDirInput
    $cfgDir  = $ConfigDirInput

    if (-not $saveDir) {
        if ($exeDir -and (Test-Path -LiteralPath (Join-Path $exeDir "portable.txt"))) {
            $mode = "Portable"
            $saveDir = Join-Path $exeDir "userdata"
            if (-not $cfgDir) { $cfgDir = $saveDir }
        } else {
            $mode = "Standard"
            $saveDir = Join-Path $env:LOCALAPPDATA "NinjaGaidenBlack"
            if (-not $cfgDir) { $cfgDir = Join-Path $env:APPDATA "NinjaGaidenBlack" }
        }
    } else {
        if ($exeDir -and (Test-Path -LiteralPath (Join-Path $exeDir "portable.txt"))) {
            $mode = "Portable"
        }
        if (-not $cfgDir) { $cfgDir = $saveDir }
    }

    $dataDir = $DataDirInput
    if (-not $dataDir) {
        $tryDirs = @()
        if ($saveDir) { $tryDirs += (Join-Path $saveDir "game") }
        if ($exeDir)  { $tryDirs += (Join-Path $exeDir "game") }
        if ($saveDir) {
            $locFile = Join-Path $saveDir "game-location.txt"
            if (Test-Path -LiteralPath $locFile) {
                $loc = (Get-Content -LiteralPath $locFile -TotalCount 1 -ErrorAction SilentlyContinue)
                if ($loc) { $tryDirs += $loc.Trim() }
            }
        }
        foreach ($d in $tryDirs) {
            if ($d -and (Test-Path -LiteralPath (Join-Path $d "default.xbe"))) {
                $dataDir = (Resolve-Path -LiteralPath $d).Path
                break
            }
        }
    }

    return @{
        ExeDir       = $exeDir
        Mode         = $mode
        SaveDir      = $saveDir
        ModsDir      = if ($saveDir) { Join-Path $saveDir "mods" } else { "" }
        GameDataDir  = $dataDir
        ConfigDir    = $cfgDir
        SettingsPath = if ($cfgDir) { Join-Path $cfgDir "settings.ini" } else { "" }
    }
}

function Update-SettingsIni([string]$SettingsPath) {
    $parent = Split-Path -Parent $SettingsPath
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    if (Test-Path -LiteralPath $SettingsPath) {
        $lines = [System.IO.File]::ReadAllLines($SettingsPath, [System.Text.Encoding]::UTF8)
        $found = $false
        $outLines = New-Object System.Collections.Generic.List[string]
        foreach ($line in $lines) {
            if ($line -match '^\s*text_language\s*=') {
                $outLines.Add("text_language = japanese")
                $found = $true
            } else {
                $outLines.Add($line)
            }
        }
        if (-not $found) {
            $outLines.Add("text_language = japanese")
        }
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllLines($SettingsPath, $outLines.ToArray(), $utf8NoBom)
    } else {
        $content = @(
            "# Ninja Gaiden Black settings (the settings screen writes this file)",
            "defaults = 5",
            "text_language = japanese"
        )
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllLines($SettingsPath, $content, $utf8NoBom)
    }
}

function Write-LauncherBat([string]$ExeDir) {
    $launcherPath = Join-Path $ExeDir "Play_NGB_TChinese.bat"
    $batText = "@echo off`r`nsetlocal`r`nset ""NGB_ANY_XBE=1""`r`ncd /d ""%~dp0""`r`nstart """" ""%~dp0NinjaGaidenBlack.exe"" %*`r`n"
    [System.IO.File]::WriteAllText($launcherPath, $batText, [System.Text.Encoding]::ASCII)
    return $launcherPath
}

function New-DesktopShortcut([string]$LauncherPath, [string]$ExeDir) {
    $desktop = [Environment]::GetFolderPath("Desktop")
    $lnkPath = Join-Path $desktop "Ninja Gaiden Black (繁體中文).lnk"
    $wsh = New-Object -ComObject WScript.Shell
    $sc = $wsh.CreateShortcut($lnkPath)
    $sc.TargetPath = $LauncherPath
    $sc.WorkingDirectory = $ExeDir
    $sc.IconLocation = (Join-Path $ExeDir "NinjaGaidenBlack.exe") + ",0"
    $sc.Description = "啟動 Ninja Gaiden Black Recompiled 繁體中文版（自動帶入 NGB_ANY_XBE=1）"
    $sc.Save()
    return $lnkPath
}

# ==================== 主流程 ====================

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Ninja Gaiden Black Recompiled 繁體中文化安裝程式" -ForegroundColor Green
Write-Host "============================================================" -ForegroundColor Cyan

if (-not (Test-Path -LiteralPath $ManifestPath)) {
    Write-Err "找不到補丁清單：$ManifestPath"
    exit 1
}

$running = Get-Process -Name "NinjaGaidenBlack" -ErrorAction SilentlyContinue
if ($running) {
    Write-Err "偵測到 NinjaGaidenBlack.exe 正在執行中，請先關閉遊戲再安裝！"
    exit 1
}

$manifest = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
Write-Info "模組版本：v$($manifest.version)（建置日期：$($manifest.build_date)，共 $($manifest.file_count) 個補丁）"
Write-Host ""

$layout = Resolve-Layout -ExeDirInput $GameExeDir -DataDirInput $GameDataDir -SaveDirInput $SaveDir -ConfigDirInput $ConfigDir

if (-not $layout.GameDataDir -or -not (Test-Path -LiteralPath (Join-Path $layout.GameDataDir "default.xbe"))) {
    if ($Yes) {
        Write-Err "找不到已安裝的遊戲資料夾（需包含 default.xbe）。請先執行一次 NinjaGaidenBlack.exe 完成光碟匯入，或以 -GameExeDir / -GameDataDir 指定路徑。"
        exit 1
    }
    Write-Warn "未自動偵測到 NinjaGaidenBlack.exe 或已解壓的遊戲資料，請手動選擇 NinjaGaidenBlack.exe..."
    $picked = Select-GameExeInteractive
    if (-not $picked) {
        Write-Warn "已取消安裝。"
        exit 1
    }
    $layout = Resolve-Layout -ExeDirInput $picked -DataDirInput "" -SaveDirInput $SaveDir -ConfigDirInput $ConfigDir
}

if (-not $layout.GameDataDir -or -not (Test-Path -LiteralPath (Join-Path $layout.GameDataDir "default.xbe"))) {
    Write-Err "找不到 default.xbe！請確認您已至少執行過一次 NinjaGaidenBlack.exe 並匯入美版零售光碟（NTSC-U）。"
    exit 1
}

if (-not $layout.ExeDir -and -not $Yes) {
    Write-Warn "已找到遊戲資料（標準安裝模式），但尚未定位 NinjaGaidenBlack.exe。"
    Write-Host "（選擇 NinjaGaidenBlack.exe 可自動在該資料夾建立一鍵啟動器 Play_NGB_TChinese.bat；按取消則略過建立啟動器）"
    $pickedExe = Select-GameExeInteractive
    if ($pickedExe -and (Test-Path -LiteralPath (Join-Path $pickedExe "NinjaGaidenBlack.exe"))) {
        $layout.ExeDir = (Resolve-Path -LiteralPath $pickedExe).Path
    }
}

Write-Host "偵測到的安裝配置：" -ForegroundColor White
Write-Host ("  安裝模式   : {0}" -f $(if ($layout.Mode -eq "Portable") { "可攜模式（偵測到 portable.txt）" } else { "標準安裝模式（%LOCALAPPDATA% / %APPDATA%）" }))
Write-Host ("  主程式目錄 : {0}" -f $(if ($layout.ExeDir) { $layout.ExeDir } else { "（未指定，將略過建立 Play_NGB_TChinese.bat）" }))
Write-Host ("  遊戲資料夾 : {0}" -f $layout.GameDataDir)
Write-Host ("  Mods 目錄  : {0}" -f $layout.ModsDir)
Write-Host ("  設定檔     : {0}" -f $layout.SettingsPath)
Write-Host ""
Write-Host "安裝將執行以下動作：" -ForegroundColor Yellow
Write-Host "  1. 讀取您的原版遊戲檔案，套用差異補丁產生 27 個繁中 .afs 至 mods\（不修改原版 game\*.afs）"
Write-Host "  2. 備份原版 default.xbe 為 default.xbe.ngb_orig，並修補 default.xbe 的 .rdata 文字資料"
Write-Host "  3. 將 settings.ini 的 text_language 設為 japanese"
if ($layout.ExeDir) {
    Write-Host "  4. 於主程式目錄建立 Play_NGB_TChinese.bat（自動帶入 NGB_ANY_XBE=1）"
}
Write-Host ""

if (-not $Yes) {
    $ans = Read-Host "確認開始安裝？[Y/n]"
    if ($ans -and $ans -notmatch '^[Yy]') {
        Write-Warn "已取消安裝。"
        exit 0
    }
}

if (-not (Test-Path -LiteralPath $layout.ModsDir)) {
    New-Item -ItemType Directory -Path $layout.ModsDir -Force | Out-Null
}

$sw = [System.Diagnostics.Stopwatch]::StartNew()
$installedMods = New-Object System.Collections.Generic.List[string]
$idx = 0
$total = $manifest.files.Count

foreach ($entry in $manifest.files) {
    $idx++
    $fn = $entry.file
    $patchFile = Join-Path $PatchDir $entry.patch
    if (-not (Test-Path -LiteralPath $patchFile)) {
        Write-Err "遺失補丁檔：$patchFile"
        exit 1
    }

    $patchGzRaw = [System.IO.File]::ReadAllBytes($patchFile)
    if ((Get-BytesSha256 $patchGzRaw) -ne $entry.patch_gz_sha256) {
        Write-Err "補丁檔校驗失敗（檔案可能已損毀）：$fn"
        exit 1
    }
    $patchBytes = Read-GzipBytes $patchFile

    if ($entry.target -eq "game" -and $fn -eq "default.xbe") {
        $xbePath = Join-Path $layout.GameDataDir "default.xbe"
        $bakPath = $xbePath + ".ngb_orig"
        $srcPath = $xbePath
        $needBackup = $true

        if (Test-Path -LiteralPath $bakPath) {
            $srcPath = $bakPath
            $needBackup = $false
        }
        $origBytes = [System.IO.File]::ReadAllBytes($srcPath)
        $origSha = Get-BytesSha256 $origBytes
        $exactMatch = ($origSha -eq $entry.orig_sha256)
        $offsetShift = 0

        if (-not $exactMatch) {
            # 支援 media-patched 美版光碟（標頭不同但 16 個區段與 .rdata 相同，比照 ngbrecomp src/install.c）
            $rinfo = Get-XbeRdataInfo $origBytes
            if ($null -eq $rinfo -or $rinfo.Size -ne [int]$entry.rdata_size) {
                Write-Err "default.xbe 不是美版零售 Ninja Gaiden Black（NTSC-U），或已被非本模組工具修改。"
                Write-Err "來源檔案：$srcPath（SHA-256: $origSha）"
                exit 1
            }
            $rdataSha = Get-SliceSha256 $origBytes $rinfo.Raw $rinfo.Size
            if ($rdataSha -ne $entry.orig_rdata_sha256) {
                Write-Err "default.xbe 的 .rdata 區段雜湊不符（非原版美版零售光碟，或已遭其他修改）。"
                Write-Err "來源檔案：$srcPath（.rdata SHA-256: $rdataSha）"
                exit 1
            }
            $offsetShift = $rinfo.Raw - [int]$entry.rdata_raw_offset
            Write-Warn "  [$idx/$total] 偵測到 media-patched 美版 default.xbe（.rdata 校驗通過，位移補正 $offsetShift）"
        }

        if ($needBackup) {
            [System.IO.File]::Copy($xbePath, $bakPath, $false)
        }

        $patchedBytes = Apply-NgbPatch -OrigBytes $origBytes -PatchBytes $patchBytes -OffsetShift $offsetShift

        if ($exactMatch) {
            $outSha = Get-BytesSha256 $patchedBytes
            if ($outSha -ne $entry.patched_sha256) {
                Write-Err "default.xbe 修補後 SHA-256 驗證失敗！"
                exit 1
            }
        } else {
            $rinfo2 = Get-XbeRdataInfo $patchedBytes
            $outRdataSha = Get-SliceSha256 $patchedBytes $rinfo2.Raw $rinfo2.Size
            if ($outRdataSha -ne $entry.patched_rdata_sha256) {
                Write-Err "default.xbe 修補後 .rdata 驗證失敗！"
                exit 1
            }
        }

        $tmpOut = $xbePath + ".ngb_tmp"
        [System.IO.File]::WriteAllBytes($tmpOut, $patchedBytes)
        Move-Item -LiteralPath $tmpOut -Destination $xbePath -Force
        Write-Ok ("  [{0,2}/{1}] {2,-16} -> game\default.xbe（原檔備份 default.xbe.ngb_orig）" -f $idx, $total, $fn)
    } else {
        $origPath = Join-Path $layout.GameDataDir $fn
        if (-not (Test-Path -LiteralPath $origPath)) {
            Write-Err "找不到原版遊戲檔：$origPath"
            exit 1
        }
        $origBytes = [System.IO.File]::ReadAllBytes($origPath)
        $origSha = Get-BytesSha256 $origBytes
        if ($origSha -ne $entry.orig_sha256) {
            Write-Err "$fn 原檔 SHA-256 不符（請確認為美版零售 NTSC-U 光碟資料）。"
            Write-Err "實際：$origSha`n預期：$($entry.orig_sha256)"
            exit 1
        }
        $patchedBytes = Apply-NgbPatch -OrigBytes $origBytes -PatchBytes $patchBytes -OffsetShift 0
        $outSha = Get-BytesSha256 $patchedBytes
        if ($outSha -ne $entry.patched_sha256) {
            Write-Err "$fn 修補後 SHA-256 驗證失敗！"
            exit 1
        }
        $dstPath = Join-Path $layout.ModsDir $fn
        $tmpOut = $dstPath + ".ngb_tmp"
        [System.IO.File]::WriteAllBytes($tmpOut, $patchedBytes)
        Move-Item -LiteralPath $tmpOut -Destination $dstPath -Force
        $installedMods.Add($fn)
        Write-Host ("  [{0,2}/{1}] {2,-16} -> mods\{2}" -f $idx, $total, $fn)
    }
}

# 更新 settings.ini
Update-SettingsIni $layout.SettingsPath
Write-Ok "已更新設定檔：$($layout.SettingsPath)（text_language = japanese）"

# 建立啟動器與選配桌面捷徑
$launcherPath = ""
$shortcutPath = ""
if ($layout.ExeDir -and (Test-Path -LiteralPath (Join-Path $layout.ExeDir "NinjaGaidenBlack.exe"))) {
    $launcherPath = Write-LauncherBat $layout.ExeDir
    Write-Ok "已建立啟動器：$launcherPath"

    $makeSc = $false
    if ($CreateShortcut) {
        $makeSc = $true
    } elseif (-not $NoShortcut -and -not $Yes) {
        $scAns = Read-Host "是否在桌面建立『Ninja Gaiden Black (繁體中文)』捷徑？[Y/n]"
        if (-not $scAns -or $scAns -match '^[Yy]') {
            $makeSc = $true
        }
    }
    if ($makeSc) {
        try {
            $shortcutPath = New-DesktopShortcut -LauncherPath $launcherPath -ExeDir $layout.ExeDir
            Write-Ok "已建立桌面捷徑：$shortcutPath"
        } catch {
            Write-Warn "無法建立桌面捷徑（不影響遊戲）：$($_.Exception.Message)"
        }
    }
}

# 寫入安裝紀錄，供 uninstall.ps1 精準還原
$receipt = [ordered]@{
    mod_id        = $manifest.id
    version       = $manifest.version
    installed_at  = (Get-Date).ToString("o")
    mode          = $layout.Mode
    exe_dir       = $layout.ExeDir
    game_data_dir = $layout.GameDataDir
    save_dir      = $layout.SaveDir
    mods_dir      = $layout.ModsDir
    settings_path = $layout.SettingsPath
    launcher_path = $launcherPath
    shortcut_path = $shortcutPath
    mods_files    = $installedMods.ToArray()
}
$receiptPath = Join-Path $layout.SaveDir "ngb_tchinese_installed.json"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($receiptPath, ($receipt | ConvertTo-Json -Depth 4), $utf8NoBom)

$sw.Stop()
Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Ok ("安裝完成！共處理 {0} 個檔案，耗時 {1:N1} 秒。" -f $total, $sw.Elapsed.TotalSeconds)
Write-Host ""
if ($launcherPath) {
    Write-Host "請雙擊以下啟動器開始遊戲（勿直接雙擊 NinjaGaidenBlack.exe，否則 XBE 檢查會擋下）：" -ForegroundColor Yellow
    Write-Host "  $launcherPath" -ForegroundColor White
} else {
    Write-Host "啟動遊戲時請先設定環境變數 NGB_ANY_XBE=1 再執行 NinjaGaidenBlack.exe。" -ForegroundColor Yellow
}
Write-Host "進遊戲後若字幕未顯示，請確認 OPTIONS > Language > Subtitles = On。" -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Cyan
