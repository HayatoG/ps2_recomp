<#
.SYNOPSIS
  Oraculo do fluxo do GS: roda o port N vezes com PS2X_GS_STREAM_HASH e compara os resumos.

.DESCRIPTION
  Cada rodada usa tools/perf_run.ps1 (mesmo log e mesma pasta de saida) com o ambiente dado mais
  PS2X_GS_STREAM_HASH=<OutDir>\<Tag>_r<i>.gshash.txt. Compara as rodadas no prefixo comum (a ultima linha pode
  ficar cortada no encerramento) e, se -Expect for dado, confere o md5 do arquivo com o numero de linhas esperado
  (-Lines, padrao: as do maior arquivo). Codigo de saida: 0 deterministico e igual ao esperado; 1 caso contrario.
  Use com PS2X_GUEST_CLOCK_ONLY=1 no -Env para o tempo do jogo nao depender do PC.

.EXAMPLE
  ..\tools\gs_oracle.ps1 -Tag oracle_x -Exe work\...\ps2EntryRunner.exe -ExeArgs work\SLES_530.20 `
     -PadScript pad_scripts\profile_scene3d.txt -Env "PS2X_GS=hw;PS2X_TARGET_FPS=0;PS2X_GUEST_CLOCK_ONLY=1" `
     -Expect f4e6cffd993a215d2508ecc295bf2de5 -Lines 8400
#>
param(
    [Parameter(Mandatory)][string]$Exe,
    [string[]]$ExeArgs = @(),
    [Parameter(Mandatory)][string]$PadScript,
    [string]$Env = '',
    [Parameter(Mandatory)][string]$Tag,
    [int]$Rounds = 2,
    [string]$Expect = '',
    [int]$Lines = 0,
    [string]$OutDir = 'logs\perf',
    [int]$TimeoutSec = 900
)
$ErrorActionPreference = 'Stop'
[void](New-Item -ItemType Directory -Force $OutDir)
$OutDir = (Resolve-Path $OutDir).Path
$logPath = Join-Path $OutDir "gs_oracle_$Tag.log"
function Write-Log([string]$Level, [string]$Message) {
    $line = '{0} {1} gs_oracle: {2}' -f (Get-Date -Format 'yyyy-MM-ddTHH:mm:ss'), $Level, $Message
    Add-Content -Encoding UTF8 -Path $logPath -Value $line
    Write-Host $line
}
function Get-PrefixMd5([string[]]$Text, [int]$Count) {
    $md5 = [Security.Cryptography.MD5]::Create()
    $bytes = [Text.Encoding]::ASCII.GetBytes((($Text | Select-Object -First $Count) -join "`n") + "`n")
    return ([BitConverter]::ToString($md5.ComputeHash($bytes)) -replace '-', '').ToLowerInvariant()
}

$perfRun = Join-Path $PSScriptRoot 'perf_run.ps1'
$results = @()
for ($i = 1; $i -le $Rounds; $i++) {
    $hashFile = Join-Path $OutDir "${Tag}_r$i.gshash.txt"
    Remove-Item -ErrorAction SilentlyContinue $hashFile
    $envText = (@($Env.Trim(';'), "PS2X_GS_STREAM_HASH=$hashFile") | Where-Object { $_ }) -join ';'
    Write-Log 'INFO' "rodada $i/$Rounds"
    & $perfRun -Tag "${Tag}_r$i" -Exe $Exe -ExeArgs $ExeArgs -PadScript $PadScript -Env $envText -OutDir $OutDir -TimeoutSec $TimeoutSec | Out-Null
    if (-not (Test-Path $hashFile)) { Write-Log 'ERROR' "rodada $i nao gerou $hashFile"; exit 1 }
    $text = Get-Content $hashFile
    $md5 = (Get-FileHash $hashFile -Algorithm MD5).Hash.ToLowerInvariant()
    $results += [pscustomobject]@{ Round = $i; Lines = $text.Count; Md5 = $md5; Text = $text }
    Write-Log 'INFO' ("rodada {0}: {1} linhas, md5 {2}" -f $i, $text.Count, $md5)
}

$common = ($results | Measure-Object -Property Lines -Minimum).Minimum
$prefix = $results | ForEach-Object { Get-PrefixMd5 $_.Text $common }
$deterministic = @($prefix | Select-Object -Unique).Count -eq 1
if ($deterministic) {
    Write-Log 'INFO' "deterministico: $Rounds rodadas iguais nas primeiras $common linhas"
} else {
    $a = $results[0].Text; $b = $results[1].Text
    $first = 0; while ($first -lt $common -and $a[$first] -eq $b[$first]) { $first++ }
    Write-Log 'ERROR' ("NAO deterministico: primeira linha diferente {0}: '{1}' x '{2}'" -f ($first + 1), $a[$first], $b[$first])
}

$ok = $deterministic
if ($Expect) {
    $want = if ($Lines -gt 0) { $Lines } else { ($results | Measure-Object -Property Lines -Maximum).Maximum }
    $full = $results | Where-Object { $_.Lines -ge $want } | Select-Object -First 1
    if (-not $full) {
        Write-Log 'ERROR' "nenhuma rodada chegou a $want linhas"; $ok = $false
    } else {
        $got = Get-PrefixMd5 $full.Text $want
        if ($got -eq $Expect.ToLowerInvariant()) { Write-Log 'INFO' "igual ao esperado ($Expect, $want linhas)" }
        else { Write-Log 'ERROR' "DIFERENTE do esperado: obtido $got, esperado $Expect ($want linhas)"; $ok = $false }
    }
}
if ($ok) { exit 0 } else { exit 1 }
