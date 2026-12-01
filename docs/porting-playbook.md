# Guia de port: de um dump de PS2 a um jogo rodando no PC

> **Estudo de caso / Case study**
>
> **PT-BR:** este projeto é apenas um estudo de caso, uma pesquisa pessoal sobre recompilação estática e engenharia reversa, e não um produto. O desenvolvimento só continuará no meu tempo disponível, quando possível: sem prazos, sem garantia de conclusão e sem suporte.
>
> **EN:** this project is only a case study, personal research into static recompilation and reverse engineering, not a product. Development will only continue in my available time, when possible: no deadlines, no guarantee of completion and no support.

O método que levou o primeiro jogo (`ghost_pc`) do dump ao jogo jogável, escrito para ser repetido em outros jogos.
Cada passo diz **o que fazer**, **com qual ferramenta da base** e **como saber que deu certo**. Regras do projeto:
`../AGENTS.md`. Variáveis do runtime: [`runtime-env.md`](runtime-env.md). Arquitetura: [`ARCHITECTURE.md`](ARCHITECTURE.md).

## 0. Esqueleto do jogo

```
.\tools\new_game.ps1 -Dir <jogo> -Name "<Nome>" -Serial SLUS_123.45 -Region NTSC-U -GitInit
```

Cria `<jogo>/` (repositório próprio, ignorado pela base) com `AGENTS.md`, `README.md` com o aviso bilíngue,
`game.toml`, `.gitignore` que protege dump/`work/`/logs, e as pastas `docs/`, `pad_scripts/`, `patches/`, `logs/`.
Coloque o dump do usuário dentro de `<jogo>/` (nunca versionado).

## 1. Validar e extrair o dump

| Passo | Comando | Pronto quando |
|---|---|---|
| Hash do ELF de boot | `ps2launch verify --game <jogo>` com `boot_elf_sha256 = ""`: recusa e imprime o hash "obtido" | hash colado no `game.toml`; `verify` passa |
| Extrair | `ps2launch extract --game <jogo>` (liste em `[extract] files` os arquivos que o jogo abre) | `<jogo>/work/` com o ELF, `SYSTEM.CNF`, `MODULES/` e os dados |
| Hashes dos arquivos | `ps2launch hashes --game <jogo>` | bloco `[[dump.file]]` colado no `game.toml`; `verify --deep` passa |

Ferramentas avulsas: `tools/extract_iso.py` (ISO 9660), `tools/iop_modules.py` (lista os IRX e o IOPRP),
`tools/fpk.py`, `tools/v3a.py`, `tools/zim.py` (contêineres e texturas vistos no primeiro jogo; podem não servir).

## 2. Análise estática (Ghidra + R5900)

1. Importar o ELF no Ghidra com a extensão `ghidra-emotionengine-reloaded` (linguagem `r5900:LE:32:default`),
   rodar a análise uma vez e salvar o projeto **fora do git** (`docs/tools.md`).
2. Criar funções que o Ghidra não acha: `tools/ghidra/CreateMissingFunctions.java`,
   `CreateFunctionsFromPointers.java` (tabelas de ponteiros), `CreateFunctionsAt.java`.
3. Ler as strings do SDK (`PsIIlib*`, `IOPRP*.IMG`) para saber a versão das bibliotecas e reconhecer funções padrão
   (`sceGs*`, `sceDma*`, `sceVif*`, `scePad*`, `sceCd*`, `sceSif*`).
4. Exportar nomes conhecidos com `tools/ghidra/ApplySymbolsCsv.java` e registrar endereços em `<jogo>/docs/`.

> Cuidado com memória: o Ghidra com o MCP ReVa pode passar de vários GB. Uma análise completa por vez, nunca em
> paralelo com o jogo ou com o build.

## 3. Recompilação estática (PS2Recomp)

1. Clonar o PS2Recomp em `third_party/` e anotar o commit base em `<jogo>/patches/README.md`.
2. Gerar o TOML de recompilação a partir do Ghidra e corrigir com `tools/fix_recomp_toml.py`.
3. Rodar o ciclo `tools/recomp_cycle.ps1` (recompila, `tools/sync_recomp_output.py` copia o C++ gerado para
   `<jogo>/work/ps2recomp_game/`).
4. Compilar o runtime: `tools/build.ps1` a partir de `<jogo>/` (build de performance sem LTCG; tem lock para builds
   concorrentes).
5. Guardar as mudanças do runtime como patches do jogo (no `ghost_pc`: `tools/sync_patches.ps1`, que verifica com
   `git apply --check` sobre o original).

Pronto quando: o executável abre e chega ao primeiro `VSYNC` sem exceção.

## 4. Primeiro boot até o menu

Sintomas comuns e onde olhar (todos apareceram no primeiro jogo):

| Sintoma | Causa provável | Onde |
|---|---|---|
| Pulo para endereço sem função | função não criada no Ghidra (tabela de ponteiros, código após `jr`) | passo 2.2, recompilar |
| Trava esperando IOP/SIF | módulo IRX sem emulação de alto nível (CDVD, som, pad, memory card) | runtime `iop/`, logs do SIF |
| Tela preta com o jogo rodando | caminho do GIF (PATH1/2/3) ou VIF não tratado; `PS2X_GS_DEBUG` mostra tags cortadas | runtime `gs/`, `ps2_vif1_interpreter.cpp` |
| Velocidade errada | o jogo conta VBlanks; NTSC/PAL diferente do esperado | `PS2X_VIDEO_HZ`, seção 7 |

Use o pad virtual (`PS2X_PAD_SCRIPT`, `<jogo>/pad_scripts/*.txt`) para chegar sempre ao mesmo ponto.

## 5. Rotas de teste e oráculos (antes de otimizar qualquer coisa)

1. **Rota determinística:** um roteiro de pad que vai do boot até uma cena 3D e roda alguns minutos de jogo, com
   `PS2X_GUEST_CLOCK_ONLY=1` (o tempo do jogo não depende do PC) e capturas em vsyncs fixos (`PS2X_SHOT_DIR`).
2. **Oráculo do fluxo do GS:** `PS2X_GS_STREAM_HASH=<arquivo>` grava um hash por vsync de tudo que entra no GS.
   Duas rodadas devem dar o mesmo md5; uma otimização que não deve mudar a imagem não pode mudá-lo.
   `tools/gs_oracle.ps1 -Tag X -Exe ... -PadScript ... -Env "...;PS2X_GUEST_CLOCK_ONLY=1" -Expect <md5> -Lines <n>`
   faz as rodadas, compara e devolve código 0/1 (dá para usar antes de cada commit).
3. **Regressão de imagem:** `tools/image_regress.py REF CAND` compara pastas de capturas (PSNR por quadro).
4. **Medição:** `tools/perf_run.ps1 -Tag X -Exe ... -PadScript ... -Env "..."` grava tempo, vsync/s, CPU, RAM,
   GPU e o CSV de FPS em `<jogo>/logs/perf/`; `tools/report_charts.py` e `tools/profile_report.py` fazem os
   gráficos; o amostrador (`PS2X_PROFILE_*`) + `tools/resolve_profile.py` dá o tempo por função.

## 6. Imagem certa: comparar com uma referência

- **Referência:** o PCSX2 com renderizador de **software** (o de hardware tem as próprias aproximações). O
  `tools/pcsx2_drive.ps1` roda um roteiro de teclas e captura a janela do PCSX2 por PrintWindow (só manda teclas
  com o PCSX2 em primeiro plano). BIOS só do usuário, só local.
- **Gravar e reproduzir:** grave o quadro do defeito (`PS2X_GS_RECORD`, backend de CPU sem faixas) e reproduza fora
  do jogo com o `gsreplay` (no `ghost_pc/tools/gsreplay`; candidato a vir para a base): `hwcompare` (CPU contra GPU
  por buffer), `pixeltrace` (quem pintou um pixel), `touch` (quem escreveu num endereço da memória de vídeo).
- **Siga o pixel, não a cena:** descubra qual primitiva e qual textura geram o pixel errado e só então qual peça
  (VIF, GIF, VU1, GS) entregou o dado errado.

Defeitos de emulação já resolvidos (procure primeiro por eles):

| Defeito | Causa | Doc no `ghost_pc` |
|---|---|---|
| Franjas verde/magenta em sprites | UV de sprite arredondado errado na matriz de cor PSMT8 | `visual-glitches.md` |
| Brilho fraco em luzes/halos | mistura do GS `Cd·Ad/128` (fator até 2,0) não cabe na mistura fixa do D3D: calcular no shader | `gs-hw-backend.md` 2.2 |
| Texturas trocadas, geometria faltando ou solta no céu | `DIRECT` do VIF1 cortado entre blocos de DMA tratado como continuação de imagem; o GIF precisa de estado por caminho | `visual-glitches.md` |
| Menus/HUD sumindo e voltando, "animação que se repete" | limite arbitrário de tags na cadeia de DMA descartando o fim da lista de desenho | `visual-glitches.md` |
| Capturas pretas no renderizador de GPU | captura lida do lado da CPU; ler a superfície exibida da GPU | `gs-hw-backend.md` 2.4 |

## 7. Ritmo, 60 Hz e desempenho

- Muitos jogos desenham 1 quadro a cada 2 VBlanks: a 50 Hz (PAL) isso limita a 25 quadros/s. Rodar o vídeo a 60 Hz
  (`PS2X_VIDEO_HZ=60`) só é seguro se o jogo tiver caminho próprio de 60 Hz ou se a lógica for corrigida (no
  `ghost_pc`: `docs/frame-pacing.md`).
- Ordem de ataque do desempenho que funcionou: VU1 em thread própria (`PS2X_THREADS=vu`), GS por GPU (`PS2X_GS=hw`),
  executor nativo de VU, otimizações do código gerado (macros VU0, flags MAC mortas com `tools/lazy_vu0_mac.py`),
  e funções quentes do jogo substituídas por versões nativas com modo de verificação. O caminho mais barato para
  estas é `tools/localize_guest_functions.py`: reescreve o C++ gerado de funções listadas com os registradores do guest
  em variáveis locais (mesmas expressões, mesmos checkpoints: oráculo igual por construção); no `ghost_pc` deu 1,9x nas
  rotinas de colisão (`ghost_pc/docs/native-collision.md`).
- Sempre: oráculo idêntico, regressão de imagem e medição na mesma rota antes de cada commit.

## 8. Launcher e distribuição

- `launcher-rs/` é genérico: lê `<jogo>/game.toml`, valida o dump, extrai e roda com as opções do usuário
  (renderizador, resolução interna, tela cheia, filtro CRT, FPS na tela, frequência do vídeo). Arte da janela:
  `<jogo>/artwork/` local, nunca versionada.
- Distribuição: só código e ferramentas; o usuário traz o próprio disco (`docs/distribution.md`, `docs/LEGAL.md`).

## 9. Checklist por sessão

1. `git fetch --all --prune` e `git pull` nos dois repositórios (base e jogo).
2. Um jogo/emulador por vez; builds e análises longas em segundo plano, com log em `<jogo>/logs/`.
3. Toda descoberta em `<jogo>/docs/` com endereço, evidência e como foi verificada.
4. Antes de commitar: `git status`, nada do jogo no índice; mensagens sem atribuição a IA.
5. Atualizar `roteiro-video.md` e o ai-memory nos marcos.
