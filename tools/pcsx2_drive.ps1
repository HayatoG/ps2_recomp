<#
.SYNOPSIS
  Dirige uma instancia do PCSX2 como referencia: captura a janela e aperta teclas em tempos definidos.

.DESCRIPTION
  Cada passo e "<segundos> <acao>", em um arquivo de texto. Acoes: shot <nome> | key <VK decimal> | hold <VK decimal> <ms> | quit.
  hold segura a tecla (ex.: analogico ligado ao teclado no PCSX2) e nao conta no tempo do roteiro.
  VK comuns: X=88, Return=13, Up=38, Down=40, Left=37, Right=39.
  Nao abre nem altera arquivos do jogo. As capturas vao para -ShotDir (fora do git) e o log para -LogFile.

.EXAMPLE
  .\tools\pcsx2_drive.ps1 -Script ghost_pc\pad_scripts\pcsx2_ref.txt -ShotDir ghost_pc\logs\pcsx2_shots -LogFile ghost_pc\logs\pcsx2_drive.log
#>
param(
    [Parameter(Mandatory)] [string] $Script,
    [Parameter(Mandatory)] [string] $ShotDir,
    [Parameter(Mandatory)] [string] $LogFile
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
Add-Type @'
using System; using System.Runtime.InteropServices;
public static class Win {
  [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetClientRect(IntPtr h, out RECT r);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
  [StructLayout(LayoutKind.Sequential)] public struct POINT { public int X, Y; }
  [DllImport("user32.dll")] public static extern bool ClientToScreen(IntPtr h, ref POINT p);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, IntPtr pid);
  [DllImport("kernel32.dll")] public static extern uint GetCurrentThreadId();
  [DllImport("user32.dll")] public static extern bool AttachThreadInput(uint a, uint b, bool attach);
  [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h);
  // Windows only lets the foreground thread change the foreground window: share its input state for the call.
  public static void Focus(IntPtr h) {
    uint fg = GetWindowThreadProcessId(GetForegroundWindow(), IntPtr.Zero), me = GetCurrentThreadId();
    bool attached = fg != 0 && fg != me && AttachThreadInput(fg, me, true);
    BringWindowToTop(h); SetForegroundWindow(h);
    if (attached) AttachThreadInput(fg, me, false);
  }
  [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, UIntPtr extra);
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr h, IntPtr dc, uint flags);
}
'@

function Write-Log([string] $Text) {
    $line = "{0} INFO {1}" -f (Get-Date).ToUniversalTime().ToString('s'), $Text
    Add-Content -Path $LogFile -Value $line -Encoding utf8
    Write-Output $line
}

function Get-GameWindow {
    $process = Get-Process pcsx2-qt -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -First 1
    if (-not $process) { throw 'PCSX2 nao esta rodando' }
    return $process.MainWindowHandle
}

function Save-Shot([string] $Name) {
    $handle = Get-GameWindow
    [Win+RECT] $rect = New-Object 'Win+RECT'
    [void][Win]::GetClientRect($handle, [ref] $rect)
    [Win+RECT] $window = New-Object 'Win+RECT'
    [void][Win]::GetWindowRect($handle, [ref] $window)
    # PrintWindow asks the window for its own pixels: never captures whatever happens to be on top of it.
    $full = New-Object System.Drawing.Bitmap ($window.R - $window.L), ($window.B - $window.T)
    $fg = [System.Drawing.Graphics]::FromImage($full)
    $dc = $fg.GetHdc()
    [void][Win]::PrintWindow($handle, $dc, 2)
    $fg.ReleaseHdc($dc)
    $origin = New-Object 'Win+POINT'
    [void][Win]::ClientToScreen($handle, [ref] $origin)
    $bitmap = New-Object System.Drawing.Bitmap ($rect.R - $rect.L), ($rect.B - $rect.T)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.DrawImage($full, 0, 0, (New-Object System.Drawing.Rectangle ($origin.X - $window.L), ($origin.Y - $window.T), $bitmap.Width, $bitmap.Height), 'Pixel')
    $fg.Dispose(); $full.Dispose()
    $bitmap.Save((Join-Path $ShotDir "$Name.png"))
    $graphics.Dispose(); $bitmap.Dispose()
}

function Send-Key([int] $VirtualKey, [int] $HoldMs = 120) {
    $handle = Get-GameWindow
    if ([Win]::GetForegroundWindow() -ne $handle) { [Win]::Focus($handle) }
    Start-Sleep -Milliseconds 100
    # keybd_event goes to the foreground window: never type into another program.
    if ([Win]::GetForegroundWindow() -ne $handle) {
        Write-Log "WARN key $VirtualKey skipped: PCSX2 is not the foreground window" | Out-Host
        return $false
    }
    [Win]::keybd_event([byte]$VirtualKey, 0, 0, [UIntPtr]::Zero)
    Start-Sleep -Milliseconds $HoldMs
    [Win]::keybd_event([byte]$VirtualKey, 0, 2, [UIntPtr]::Zero)
    return $true
}

New-Item -ItemType Directory -Force $ShotDir | Out-Null
$start = Get-Date
foreach ($row in Get-Content $Script -Encoding UTF8) {
    if ($row -match '^\s*(#|$)') { continue }
    $parts = $row -split '\s+'
    $wait = [double]$parts[0] - ((Get-Date) - $start).TotalSeconds
    if ($wait -gt 0) { Start-Sleep -Milliseconds ([int]($wait * 1000)) }
    switch ($parts[1]) {
        'shot' { Save-Shot $parts[2]; Write-Log "shot $($parts[2])" }
        'key' { if (Send-Key ([int]$parts[2])) { Write-Log "key $($parts[2])" } }
        'hold' { if (Send-Key ([int]$parts[2]) ([int]$parts[3])) { Write-Log "hold $($parts[2]) $($parts[3]) ms" } }
        'quit' { Write-Log 'quit'; return }
        default { throw "acao desconhecida: $($parts[1])" }
    }
}
