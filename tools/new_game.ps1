<#
.SYNOPSIS
  Cria o esqueleto de um jogo novo na base ps2decomp (diretório próprio, repositório próprio).

.DESCRIPTION
  Gera <Dir>/ com AGENTS.md, README.md (aviso bilíngue), game.toml (para o launcher ps2launch),
  .gitignore, docs/, src/, launcher/, pad_scripts/, patches/ e logs/.gitkeep, e acrescenta /<Dir>/ ao
  .gitignore da raiz (cada jogo é um repositório separado). Nunca sobrescreve arquivos existentes.
  Não lê nem copia nada do jogo: o dump do usuário é colocado depois, à mão, dentro de <Dir>/.

.EXAMPLE
  .\tools\new_game.ps1 -Dir automodellista_pc -Name "Auto Modellista" -Serial SLUS_206.42 -Region NTSC-U -GitInit
#>
param(
    [Parameter(Mandatory)] [ValidatePattern('^[a-z0-9_]+$')] [string] $Dir,
    [Parameter(Mandatory)] [string] $Name,
    [Parameter(Mandatory)] [ValidatePattern('^[A-Z]{4}_\d{3}\.\d{2}$')] [string] $Serial,
    [ValidateSet('PAL', 'NTSC-U', 'NTSC-J')] [string] $Region = 'PAL',
    [switch] $GitInit
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$game = Join-Path $root $Dir
$utf8 = New-Object System.Text.UTF8Encoding $false
$logFile = Join-Path $game 'logs\new_game.log'

function Write-Log([string] $Level, [string] $Text) {
    $line = '{0} {1} new_game: {2}' -f (Get-Date).ToString('s'), $Level, $Text
    if (Test-Path (Split-Path $logFile)) { [IO.File]::AppendAllText($logFile, $line + "`n", $utf8) }
    Write-Output $line
}

function New-TextFile([string] $Rel, [string] $Text) {
    $path = Join-Path $game $Rel
    if (Test-Path $path) { Write-Log 'WARN' "mantido (já existe): $Rel"; return }
    New-Item -ItemType Directory -Force (Split-Path $path) | Out-Null
    [IO.File]::WriteAllText($path, $Text.Replace("`r`n", "`n"), $utf8)
    Write-Log 'INFO' "criado: $Rel"
}

$notice = @'
> **Estudo de caso / Case study**
>
> **PT-BR:** este projeto é apenas um estudo de caso, uma pesquisa pessoal sobre recompilação estática e engenharia reversa, e não um produto. O desenvolvimento só continuará no meu tempo disponível, quando possível: sem prazos, sem garantia de conclusão e sem suporte.
>
> **EN:** this project is only a case study, personal research into static recompilation and reverse engineering, not a product. Development will only continue in my available time, when possible: no deadlines, no guarantee of completion and no support.
'@
$videoHz = if ($Region -eq 'PAL') { '50' } else { '60' }

New-Item -ItemType Directory -Force (Join-Path $game 'logs') | Out-Null
Write-Log 'INFO' "jogo=$Dir nome=""$Name"" serial=$Serial regiao=$Region"

New-TextFile 'logs\.gitkeep' ''
foreach ($d in 'docs', 'src', 'launcher', 'pad_scripts', 'patches') { New-TextFile "$d\.gitkeep" '' }

New-TextFile 'AGENTS.md' @"
# $Dir — $Name (PS2, $Region)

> **Estudo de caso / Case study:** o projeto é só um estudo de caso, desenvolvido no tempo disponível do autor, quando possível. Manter o aviso bilíngue (PT-BR/EN) no topo do ``README.md`` e dos docs principais. / The project is only a case study, developed in the author's available time, when possible. Keep the bilingual notice at the top of ``README.md`` and the main docs.

Tudo que é **específico deste jogo** mora aqui. Regras, método e ferramentas genéricas ficam na raiz
(``../AGENTS.md``, ``../docs/porting-playbook.md``, ``../tools/``) e valem também neste diretório. Leia a raiz primeiro.

## Alvo

| Item | Valor |
|---|---|
| Serial / executável de boot | ``$Serial`` (sha256: [PREENCHER: ``ps2launch verify`` imprime o hash obtido]) |
| Vídeo | $Region |
| SDK | [PREENCHER: strings ``PsIIlib*`` / ``IOPRP*.IMG``] |
| Projeto Ghidra (ReVa) | ``/$Serial``, linguagem ``r5900:LE:32:default`` |

## Layout

``````
$Dir/
├─ AGENTS.md          # este arquivo
├─ *.iso              # dump do usuário — NÃO versionado
├─ game.toml          # identificação e hashes do dump para o launcher
├─ work/              # extraído do dump + projeto do PS2Recomp — NÃO versionado
├─ logs/              # logs de todas as ferramentas — NÃO versionado
├─ docs/              # descobertas: endereços, formatos, decisões
├─ pad_scripts/       # roteiros do pad virtual (rotas de teste e medição)
├─ patches/           # commit base do PS2Recomp + patches do runtime/gerador
└─ src/, launcher/    # código específico do port, se houver
``````

## Estado

- [ ] Dump validado (``ps2launch verify``) e ``game.toml`` com os hashes.
- [ ] ELF analisado no Ghidra e exportado para o PS2Recomp.
- [ ] Primeiro boot do recompilado (menu).
- [ ] Rota de teste (``pad_scripts/``) e oráculo do fluxo do GS registrados.
"@

New-TextFile 'README.md' @"
# $Dir

$notice

Port experimental de **$Name** (PS2, $Region, ``$Serial``) para PC por recompilação estática, com a base
genérica [ps2_recomp](https://github.com/HayatoG/ps2_recomp).

> Este repositório não contém o jogo. É preciso o **dump original do próprio usuário**; o launcher valida serial e hash antes de rodar.

## Como rodar
1. Coloque a imagem do seu disco neste diretório.
2. Na raiz da base: ``launcher-rs\target\release\ps2launch.exe verify --game $Dir`` e depois ``extract`` e ``run``.

## Andamento
| Data | O quê |
|---|---|
| $(Get-Date -Format 'dd/MM/yyyy') | Esqueleto criado com ``tools/new_game.ps1``. |
"@

New-TextFile 'game.toml' @"
# Configuração do jogo para o launcher genérico (launcher-rs, ps2launch).
# Nada aqui é conteúdo do jogo: só identificação e hashes para validar o dump do usuário.

[game]
name = "$Name"
serial = "$Serial"
region = "$Region"

[dump]
iso_glob = "*.iso"
# sha256 do ELF de boot: ``ps2launch verify --game $Dir`` recusa e imprime o hash obtido; cole aqui.
boot_elf_sha256 = ""

[extract]
# O runtime usa o diretório do ELF como raiz do cdrom0:, então os dados do disco vão junto.
work_dir = "work"
files = ["SYSTEM.CNF", "$Serial"]

[run]
executable = "work/ps2recomp_game/out/build_perf/ps2xRuntime/ps2EntryRunner.exe"
args = ["{elf}"]

[run.env]
PS2X_TARGET_FPS = "60"
PS2X_THREADS = "vu"
PS2X_VIDEO_HZ = "$videoHz"
"@

New-TextFile '.gitignore' @'
# Conteúdo com direitos autorais / dumps do usuário (nunca commitar)
*.iso
*.bin
*.BIN
*.img
*.elf
*.irx
*.IRX
/work/
/dump/
/shots/
/mc0/
/mc1/
/artwork/
# Logs locais
/logs/*
!/logs/.gitkeep
'@

$rootIgnore = Join-Path $root '.gitignore'
$entry = "/$Dir/"
if (-not (Select-String -Path $rootIgnore -SimpleMatch -Pattern $entry -Quiet)) {
    $sep = if ([IO.File]::ReadAllText($rootIgnore).EndsWith("`n")) { '' } else { "`n" }
    [IO.File]::AppendAllText($rootIgnore, "$sep$entry`n", $utf8)
    Write-Log 'INFO' "acrescentado $entry ao .gitignore da raiz"
}

if ($GitInit -and -not (Test-Path (Join-Path $game '.git'))) {
    & git -C $game init -q
    if ($LASTEXITCODE -ne 0) { throw 'git init falhou' }
    Write-Log 'INFO' 'git init feito (sem commit; confira git status antes do primeiro commit)'
}
Write-Log 'INFO' "pronto: coloque o dump em $Dir\ e siga docs/porting-playbook.md"
