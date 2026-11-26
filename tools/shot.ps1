# Ninja Gaiden Black 視窗連拍截圖工具（供實機驗證中文化畫面用）
# 預設輸出至 $env:TEMP\ngb_tchinese_shots\<時間戳>，避免大量截圖同步進 OneDrive。
# 用法：
#   pwsh -NoProfile -ExecutionPolicy Bypass -File .\NGB_TChinese\tools\shot.ps1
#   pwsh -NoProfile -ExecutionPolicy Bypass -File .\NGB_TChinese\tools\shot.ps1 -OutDir .\shots -IntervalMs 1000 -MaxShots 600
#   pwsh -NoProfile -ExecutionPolicy Bypass -File .\NGB_TChinese\tools\shot.ps1 -Once

param(
    [string]$OutDir = "",
    [int]$IntervalMs = 1000,
    [int]$MaxShots = 600,
    [string]$ProcessName = "NinjaGaidenBlack",
    [switch]$Once
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $tempRoot = if ($env:TEMP) { $env:TEMP } else { [System.IO.Path]::GetTempPath() }
    $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $OutDir = Join-Path $tempRoot (Join-Path "ngb_tchinese_shots" $stamp)
} elseif (-not [System.IO.Path]::IsPathRooted($OutDir)) {
    $OutDir = [System.IO.Path]::GetFullPath((Join-Path (Get-Location).Path $OutDir))
}

Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

public static class WinCap {
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc cb, IntPtr lParam);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr hWnd, out RECT lpRect);
    [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr hWnd, ref POINT lpPoint);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] public static extern int GetWindowText(IntPtr hWnd, StringBuilder sb, int max);

    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);

    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }

    public static IntPtr FindProcessWindow(HashSet<uint> pids, out string title, out RECT client, out POINT origin) {
        IntPtr best = IntPtr.Zero;
        int bestArea = 0;
        string bestTitle = "";
        RECT bestRect = new RECT();
        POINT bestPt = new POINT();

        EnumWindows((hWnd, lParam) => {
            uint pid;
            GetWindowThreadProcessId(hWnd, out pid);
            if (!pids.Contains(pid) || !IsWindowVisible(hWnd) || IsIconic(hWnd)) return true;
            RECT r;
            if (!GetClientRect(hWnd, out r)) return true;
            int w = r.Right - r.Left, h = r.Bottom - r.Top;
            if (w < 100 || h < 100) return true;
            int area = w * h;
            if (area > bestArea) {
                POINT pt = new POINT { X = 0, Y = 0 };
                ClientToScreen(hWnd, ref pt);
                var sb = new StringBuilder(256);
                GetWindowText(hWnd, sb, 256);
                best = hWnd;
                bestArea = area;
                bestTitle = sb.ToString();
                bestRect = r;
                bestPt = pt;
            }
            return true;
        }, IntPtr.Zero);

        title = bestTitle;
        client = bestRect;
        origin = bestPt;
        return best;
    }
}
"@

[WinCap]::SetProcessDPIAware() | Out-Null
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
Write-Output "OUT_DIR=$OutDir"

$count = 0
while ($count -lt $MaxShots) {
    $procs = Get-Process -Name $ProcessName -ErrorAction SilentlyContinue
    if (-not $procs) {
        if ($Once) {
            Write-Output "NO_PROCESS"
            exit 1
        }
        Start-Sleep -Milliseconds $IntervalMs
        continue
    }
    $pids = [System.Collections.Generic.HashSet[uint32]]::new()
    foreach ($p in $procs) { [void]$pids.Add([uint32]$p.Id) }

    $title = ""
    $rect = New-Object WinCap+RECT
    $pt = New-Object WinCap+POINT
    $hwnd = [WinCap]::FindProcessWindow($pids, [ref]$title, [ref]$rect, [ref]$pt)
    if ($hwnd -eq [IntPtr]::Zero) {
        if ($Once) {
            Write-Output "NO_VISIBLE_WINDOW"
            exit 2
        }
        Start-Sleep -Milliseconds $IntervalMs
        continue
    }

    $w = $rect.Right - $rect.Left
    $h = $rect.Bottom - $rect.Top
    $bmp = New-Object System.Drawing.Bitmap($w, $h)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.CopyFromScreen($pt.X, $pt.Y, 0, 0, $bmp.Size)
    $ts = Get-Date -Format "HHmmss"
    $count++
    $fname = if ($Once) { "probe_test.png" } else { ("shot_{0:D4}_{1}.png" -f $count, $ts) }
    $path = Join-Path $OutDir $fname
    $bmp.Save($path, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose()
    $bmp.Dispose()
    $size = (Get-Item $path).Length
    Write-Output "SAVED $fname ${w}x${h} at ($($pt.X),$($pt.Y)) title='$title' bytes=$size"
    if ($Once) { exit 0 }
    Start-Sleep -Milliseconds $IntervalMs
}
