# Architecture

> **Estudo de caso / Case study.** PT-BR: projeto de estudo pessoal; o desenvolvimento só continua no meu tempo disponível, quando possível (sem prazos nem garantia de conclusão). EN: personal case study; development only continues in my available time, when possible (no deadlines, no guarantee of completion). Ver/see `README.md`.

Como este projeto roda um jogo de PlayStation 2 no PC: uma seção por peça do hardware ou da
biblioteca Sony que o jogo usava, dizendo o que a substitui no host e onde está esse código.
Comece por aqui; `LEGAL.md`, `tools.md` e `similar-projects.md` aprofundam outros pontos. O
glossário é a última seção ([Termos](#termos)).

Modelo de documentação: o `docs/port/ARCHITECTURE.md` do ico-pc (MIT). A abordagem técnica é
diferente: o ico-pc compila C decompilado à mão; aqui o código do jogo é **recompilado
estaticamente** do ELF. Detalhes de um jogo específico ficam em `<jogo>/docs/ARCHITECTURE.md`
(ex.: `ghost_pc/docs/ARCHITECTURE.md`).

> Estado (11/2026, com o primeiro jogo): GS por **hardware** (D3D11) e por CPU, VU1 traduzido para
> código nativo, vídeo (MPEG) funcionando. **Som e memory card** ainda não foram tratados.

## Arquivos

| caminho | o que guarda |
|---|---|
| `AGENTS.md`, `refs.txt` | regras e método (o `refs.txt` nunca é versionado) |
| `tools/` | ferramentas genéricas, com caminhos por argumento: extração de ISO, formatos, ciclo de recompilação, build, medição, relatório, Ghidra headless |
| `tools/ghidra/` | scripts Java do Ghidra: aplicar símbolos, criar funções faltantes, varredura de ponteiros, decompilar um endereço |
| `launcher-rs/` | launcher genérico em Rust (`ps2launch` e `ps2launch-gui`), lendo o `game.toml` de cada jogo |
| `launcher/ps2launcher.py` | protótipo do launcher em Python |
| `docs/` | docs genéricos (este arquivo, `LEGAL.md`, `tools.md`, `similar-projects.md`, planos do GS e do launcher) |
| `third_party/PS2Recomp/` | PS2Recomp (GPL-3.0), clonado num commit fixo e **não versionado**; os nossos patches ficam em `<jogo>/patches/` |
| `<jogo>/` | um jogo, repositório próprio: `game.toml`, `recomp/`, `docs/`, `patches/`, `pad_scripts/`, `work/` (não versionado) |

Dentro do PS2Recomp com os nossos patches (referência, nomes de pasta reais):

| caminho | o que guarda |
|---|---|
| `ps2xRecomp/` | o recompilador `ps2_recomp`: lê o ELF e um `.toml` + CSV de funções e gera C++ |
| `ps2xRuntime/include/runtime/`, `ps2xRuntime/src/lib/` | o runtime: memória, escalonador do EE, pad, áudio, VFS, VU1, GS |
| `ps2xRuntime/src/lib/Kernel/Syscalls/`, `Kernel/Stubs/` | syscalls do kernel e as funções do SDK emuladas por nome (`CD`, `DMA`, `FileIO`, `GS`, `Pad`, `SIF`, `RPC`, `MemoryCard`, `IPU`, `MPEG`…) |
| `ps2xRuntime/src/lib/gs/`, `include/runtime/gs/` | o GS: frontend (registradores, GIF, transferências), interface `GSRasterBackend` e os backends |
| `ps2xRuntime/src/lib/vu/` | VU1: interpretador e executor nativo |
| `ps2xIOP/` | emulador do IOP que carrega os módulos IRX do jogo |

## Fluxo geral

```
dump do usuário (ISO) ──launcher──► work/ (arquivos extraídos, não versionado)
ELF ──Ghidra (R5900) + scripts──► símbolos/funções (CSV) ──► .toml
.toml + ELF ──ps2_recomp──► C++ (dezenas de milhares de funções)
C++ + ps2xRuntime (+ patches do jogo) ──MSVC──► executável
launcher run ──► executável + ELF/dados do usuário
```

O ciclo inteiro, de Ghidra até o build incremental, está em `tools/recomp_cycle.ps1`; o build
sozinho, em `tools/build.ps1` (ninja do Visual Studio, com lock e log). A cópia do C++ gerado só
substitui os arquivos que mudaram (`tools/sync_recomp_output.py`). O código gerado inclui um
**prelude leve** em vez do header do runtime, então editar um header comum do runtime custa
segundos (34,6 s medidos) em vez de um rebuild completo de cerca de 12–14 minutos; mudar o que o
prelude declara, ou os stubs do `.toml`, ainda refaz tudo.

## O que roda

O código do jogo é o ELF **recompilado**: cada função MIPS R5900 vira uma função C++ que opera
sobre um contexto de registradores de 128 bits e sobre a RAM emulada. O código do EE não é
interpretado; os microprogramas da VU1 são executados por um tradutor em tempo de execução, e os
módulos do IOP por um emulador.

O executável do jogo é o `ps2EntryRunner`, linkado com o runtime e com as funções geradas. O
runtime emula o **SDK Sony por nome** (tabela em `include/ps2_call_list.h`): o jogo chama
`sceCdRead`, `scePadRead` etc. e o runtime responde em C++ sem rodar o código original da
biblioteca. Funções do SDK que o recompilador reconhece viram **stubs**; `guest_prefixes` no
`.toml` força o código do próprio jogo para os nomes escolhidos; as que precisam de tratamento
específico do jogo são substituídas por **overrides** (ver abaixo).

## EE: CPU e memória

- Os registradores GPR de 128 bits (incluindo as instruções MMI) são tipos de 128 bits no host
  com SSE/AVX; a FPU do EE e as instruções COP2 (VU0 macro) são traduzidas inline.
- A semântica precisa ser conferida: o primeiro jogo expôs erros em `vf0`, MMI, FPU e VU
  (corrigidos no patch, comparando com o PCSX2).
- A RAM do EE é um bloco do host (mesmos endereços físicos do PS2); registradores mapeados em
  memória e scratchpad seguem o mapa do EE (`include/runtime/ps2_memory.h`).
- O build de desempenho usa `/O2` com `PS2X_ENABLE_LTCG=OFF`: a otimização de programa inteiro
  estourava a pilha do linker com ~41 mil funções e não dava ganho no runtime isolado.
- A thread do jogo precisa de pilha grande (`/STACK` de 256 MB): o código recompilado usa mais
  pilha nativa do que o original.

## Kernel do EE: threads, semáforos, interrupções

`ps2xRuntime/src/lib/Kernel/EeScheduler.cpp` (`include/runtime/ee_scheduler.h`) implementa as
threads, semáforos e o despacho de interrupções do EE. Pontos que importam:

- **Vblank**: 60 Hz por padrão; `PS2X_VIDEO_HZ=50` para PAL. O launcher escolhe pela região do jogo.
- **Conclusão de DMA** é um sinal em nível, não em borda: se o aviso chega antes de o jogo
  registrar o handler, o runtime guarda o pendente e entrega depois (o "latch" do DMAC).
  Sem isso o jogo espera para sempre.
- O pacing para 30/60 FPS é feito no host (`PS2X_TARGET_FPS`).

## IOP, SIF e disco

O `ps2xIOP` **emula o IOP** e carrega os módulos IRX do próprio jogo (na ordem que o jogo pede);
parte dos serviços é HLE. Ele roda na thread do jogo, com um atalho para os períodos ociosos
(uma thread própria foi analisada e não compensa). No EE, as chamadas SIF/RPC e `fio`/`sceCd*`
são stubs em `Kernel/Stubs/`; o disco lê arquivos extraídos em `work/` pelo VFS (`ps2_vfs.cpp`),
com cache opcional na RAM do host (`ps2_vfs_cache.h`). Esperas que travam são tratadas por stubs
ou overrides do jogo.

## Pad e gamepad virtual

`Kernel/Stubs/Pad.cpp` implementa libpad. O jogo faz um handshake de modo: o primeiro jogo só
aceita **DualShock analógico (id 0x73)**, então `scePadInfoMode` anuncia esse modo; anunciar só o
digital faz o menu ignorar o controle. O **gamepad virtual** (`ps2_virtual_pad`) injeta um estado
de botões/analógicos a partir de um script indexado por frame (`<jogo>/pad_scripts/`), o que
permite navegar e medir sem ninguém apertar nada:

```
<frame> <BOTOES|-> [lx ly rx ry]     estado do pad a partir desse frame
<frame> shot [nome]                  captura o frame do guest
<frame> quit                         encerra
```

## GS

O jogo escreve pacotes GIF (por DMA ou pela VU1) → `gs_frontend.cpp` decodifica registradores e
monta primitivas → `GSRasterBackend` (`include/runtime/gs/gs_backend.h`), a fronteira entre o
frontend e o renderizador. Ela recebe primitivas com o estado completo (`GSDrawState`: TEX0,
ALPHA, TEST, ZBUF, FRAME…), CLUT, transferências de imagem, `Flush/TextureFlush/Sync`, `Present`
e leitura/escrita da VRAM. `PS2X_GS` escolhe o backend (`gs_backend_factory.cpp`):

| `PS2X_GS` | O que é |
|---|---|
| `cpu` (padrão do runtime) | rasterizador por software, na thread do jogo; é a **referência** de imagem |
| `cpu-thread`, `cpu-bands` | o mesmo rasterizador em thread própria e/ou em faixas paralelas |
| `hw` (padrão do launcher), `hw-serial` | **GS por hardware** D3D11: render targets, blend e Z da GPU, resolução interna 1..8; `hw` em thread própria |
| `d3d11` | backend anterior com ordenação no pixel shader (ROV), mais fiel e lento |

A RHI do `hw` (`gs_rhi_hw.h`) foi desenhada para receber D3D12 e Vulkan depois. O PCSX2 (GPL-3.0)
é usado como referência de desenho (`../ghost_pc/docs/gs-hw-backend.md` e `pcsx2-comparison.md`).
Filtro CRT opcional na apresentação, nunca nas capturas.

## VU1 e MPEG/IPU

O VU1 tem um executor nativo (`src/lib/vu/ps2_vu1_native.cpp`), padrão, e o interpretador
original (`PS2X_VU1_NATIVE=0`). Rodar o VU1 em thread própria (`PS2X_THREADS=vu`) é experimental:
correto, mas hoje mais lento. O IPU/MPEG (vídeos) tem HLE em `Kernel/Stubs/{IPU,MPEG}.cpp`, com
FFmpeg; o vídeo de abertura do primeiro jogo toca.

## Áudio

`ps2_audio.cpp` e `Kernel/Stubs/Audio.cpp` existem no runtime; o caminho de som do primeiro jogo
(middleware próprio sobre `libsd`/SPU2) **ainda não produz som**.

## Memory card

`Kernel/Stubs/MemoryCard.cpp` existe; **não testado**. Pastas `mc0`/`mc1` do jogo ficam fora do
git (saves).

## Patches e overrides do jogo

Nada é editado direto em `third_party/PS2Recomp`: as modificações vivem em
`<jogo>/patches/ps2xRuntime-modified.patch` (aplicado sobre uma cópia do commit base, em
`<jogo>/work/`) e os arquivos novos em `<jogo>/patches/ps2xRuntime/`; `<jogo>/patches/README.md`
fixa o commit e dá os comandos. Remendos por endereço (retornar 0/1 numa função do SDK, por
exemplo) ficam num único arquivo de overrides do jogo, registrado com
`PS2_REGISTER_GAME_OVERRIDE` e compilado no executável (não na biblioteca estática, onde o linker
o descartaria). Editar o `.toml` para o mesmo fim custa um rebuild completo.

## Diagnóstico, medição e logs

Todo programa grava log em `<jogo>/logs/` (regra 6). O runtime tem: heartbeat (`[hb]`, IRQ, pad,
leitura de memória), contador de FPS e relógio do guest, capturas de frame, log de alvos ausentes e
um **profiler de amostragem** (`ps2_sampling_profiler`, resolvido com `tools/resolve_profile.py`
contra o `.map` do linker). O launcher expõe parte disso por
`--heartbeat --peek --fps-log --shot-dir --missing-log --pad-script`. Para medir desempenho,
`tools/perf_run.ps1` (CPU, RAM, GPU e vsync/s) e `tools/report_charts.py`.

## Regressão

A verificação de fidelidade é por **imagem** (`tools/image_regress.py`): um script de pad leva o
jogo a uma tela, o runtime salva o frame do guest e comparamos com uma referência guardada fora do
git (`<jogo>/work/`). Nos caminhos que devem ser exatos (CPU, VU1, threads) a saída é idêntica
pixel a pixel; no GS por hardware vale equivalência visual (PSNR).

## Termos

- **EE**: Emotion Engine, a CPU principal (MIPS R5900).
- **IOP**: processador de I/O (MIPS R3000) que roda os módulos IRX; aqui é emulado.
- **GS**: Graphics Synthesizer, a GPU do PS2 (VRAM de 4 MB).
- **GIF**: interface que leva pacotes de desenho do EE/VU1 ao GS.
- **VU0/VU1**: unidades vetoriais; a VU0 tem modo macro (COP2), a VU1 roda microprogramas.
- **SIF/RPC**: ponte EE↔IOP.
- **Stub**: função do SDK emulada em C++ pelo runtime.
- **Override**: substituição, por endereço, de uma função do jogo.
- **Recompilação estática**: traduzir o ELF para C++ antes de rodar, sem interpretar.
- **Latch do DMAC**: guarda de um aviso de DMA que chegou antes do handler.
- **PCH / unity build**: cabeçalho pré-compilado e compilação em bloco do runtime.
