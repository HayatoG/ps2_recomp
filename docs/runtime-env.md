# Variáveis de ambiente do runtime (`PS2X_*`)

> **Estudo de caso / Case study**
>
> **PT-BR:** este projeto é apenas um estudo de caso, desenvolvido no tempo disponível do autor, quando possível: sem prazos, sem garantia de conclusão e sem suporte.
>
> **EN:** this project is only a case study, developed in the author's available time, when possible: no deadlines, no guarantee of completion and no support.

Referência das variáveis de ambiente lidas pelo runtime do port (`ps2xRuntime`, derivado do PS2Recomp com os nossos patches). Levantada **lendo o código** (`getenv` e os helpers `envString`, `EnvLower`, `EnvFlag`, `EnvUnsigned`) em `<jogo>/work/ps2recomp_game/ps2xRuntime/{src,include}`, estado de 01/12/2026. Nada aqui foi medido de novo: custos e ganhos citados vêm dos comentários do código e dos docs do jogo. Onde o código não deixa claro, está escrito **não verificado**.

Total: **81 variáveis** lidas pelo `ps2xRuntime`, mais 4 fora dele (seção 12).

## 1. Como ler este documento

- **Leitura única.** Quase todas são lidas uma vez (na inicialização ou no primeiro uso) e guardadas; mudar a variável com o jogo aberto não tem efeito.
- **Três jeitos de interpretar "ligado"** (atenção, não são iguais):
  - *flag estrita* (`EnvFlag`): só `1`, `true`, `yes`, `on` (sem diferenciar maiúsculas) ligam;
  - *primeiro caractere*: `PS2X_X=1` liga (só olha o primeiro caractere), ou "qualquer coisa que não comece com `0`";
  - *basta existir*: a variável definida com **qualquer** valor liga, inclusive `0`. Para desligar, remova a variável.
  Cada tabela diz qual regra vale.
- **Backends** (valor de `PS2X_GS`): `cpu` (serial), `cpu-thread`, `cpu-bands`, `hw` (= `hw-thread`), `hw-serial`, `d3d11`. "Todos" = vale em qualquer um.
- **Launcher**: a coluna indica a opção do `ps2launch` (`launcher-rs/`) que exporta a variável. "não" = só definindo a variável à mão (ou no `[run.env]` do `game.toml`). Precedência do launcher: linha de comando > ambiente do processo > `launcher.cfg` > `game.toml`; ver `launcher-rs/README.md`.
- Caminhos de saída relativos valem a partir do diretório de trabalho do processo do jogo; o launcher converte os dele para absolutos. Pela regra 6 do `AGENTS.md`, aponte saídas para `<jogo>/logs/`.

## 2. Vídeo e ritmo

| Variável | Valores e padrão | O que faz | Custo / efeito colateral | Backends | Launcher |
|---|---|---|---|---|---|
| `PS2X_VIDEO_HZ` | inteiro 24..120; padrão `60`. Inválido: aviso `[perf]` e 60 | Taxa do vblank emulado, usada pelo escalonador do EE (ritmo) e pelo medidor de FPS. `60` = NTSC, `50` = PAL | A lógica dos jogos segue o vblank: um título PAL a 60 Hz roda ~20 % rápido, salvo se o jogo tiver ajuste próprio (seção 11) | Todos | `--video-hz 50\|60`; sem a opção, o launcher exporta a frequência padrão do jogo (`game.toml`) |
| `PS2X_TARGET_FPS` | inteiro 0..100000; padrão `60`; `0` = sem limite. Inválido: aviso e 60 | Limite de apresentações da janela do host (`SetTargetFPS` do laço da janela) | `0` serve para benchmark; segundo o README do launcher, gasta uma thread do driver. Efeito sobre a janela própria do `hw`/`d3d11`: **não verificado** | Todos (laço da janela) | `--fps N` / `--fps-limit N` |
| `PS2X_GUEST_CLOCK_ONLY` | `1` liga (primeiro caractere); padrão desligado | Vblank, alarmes e timers disparam só pelos ciclos do EE, sem esperar o tempo do host. A execução fica determinística e o script do pad e os `shot` rodam na thread do EE, no vsync exato | **Sem ritmo de 50/60 Hz**: o jogo roda tão rápido quanto o host permitir. Só para testes, regressão e o oráculo `PS2X_GS_STREAM_HASH` | Todos | não |
| `PS2X_TIMER_RES_MS` | inteiro em ms; padrão `0` (desligado) | Chama `timeBeginPeriod(ms)` no Windows para que esperas curtas das threads não arredondem para o tick de ~15,6 ms | Opt-in: o comentário do código registra "nenhum ganho medido (05/11)". Muda a resolução do timer do sistema enquanto o processo vive. Só Windows | Todos | não |

## 3. GS: escolha do renderizador e apresentação

| Variável | Valores e padrão | O que faz | Custo / efeito colateral | Backends | Launcher |
|---|---|---|---|---|---|
| `PS2X_GS` | `cpu` (= `cpu-serial`), `cpu-thread` (= `cpu-mt`), `cpu-bands`, `hw` (= `hw-thread`), `hw-serial`, `d3d11`. **Sem a variável o runtime usa `cpu`**; valor desconhecido: aviso e `cpu` | Escolhe o backend de rasterização do GS. `cpu`: referência serial na thread do jogo. `cpu-thread`: GS em thread própria, com faixas por padrão. `cpu-bands`: faixas sem thread de GS. `hw`: renderizador por hardware (D3D11) em thread própria. `hw-serial`: o mesmo na thread do jogo. `d3d11`: backend antigo ("ROV") | `hw`/`hw-serial`/`d3d11` só existem em build com `PS2X_HAS_GS_GPU` (Windows); sem isso, aviso `using cpu`. A imagem do `hw` não é byte-idêntica à da CPU | — | `--renderer R` (o perfil recomendado do launcher exporta `hw`) |
| `PS2X_GS_SCALE` | inteiro, limitado a 1..8; padrão `1` | Resolução interna do renderizador por hardware (múltiplo da nativa). O filtro CRT também lê o valor para achar o número de linhas originais | Mais VRAM e GPU; muda a imagem (mais nítida). O launcher avisa com escala > 2 e pouca RAM/VRAM | `hw`, `hw-serial` (ignorada nos demais) | `--internal-scale N` (só exporta com `hw`/`hw-serial`) |
| `PS2X_GS_VSYNC` | flag estrita; padrão desligado | Sincronia vertical na apresentação D3D11 | Limita o FPS à taxa do monitor. Sem efeito nos renderizadores de CPU | `hw`, `hw-serial`, `d3d11` | `--vsync` |
| `PS2X_FULLSCREEN` | `1` liga; padrão desligado (desde 01/12/2026) | Janela em tela cheia sem borda no monitor atual, com letterbox 4:3 e cursor oculto. Alt+Enter ou F11 alternam durante o jogo | — | `hw`, `hw-serial` | `--fullscreen` |
| `PS2X_GS_FILTER` | `linear`; qualquer outro valor (ou ausente) = ponto | Filtro de ampliação na apresentação da janela D3D11 | Muda a imagem exibida (suaviza); não altera o que o GS desenha | `hw`, `hw-serial`, `d3d11` | não |
| `PS2X_GS_WINDOW` | `0`, `false`, `off`, `no` escondem; padrão: janela visível | Mostra ou esconde a janela própria do backend D3D11 | Com a janela escondida, a saída volta para a janela do host | `hw`, `hw-serial`, `d3d11` | não |
| `PS2X_HOST_WINDOW` | exatamente `1` liga; padrão desligado | Mantém a janela do host (raylib) visível mesmo quando o backend apresenta na própria janela. Por padrão ela é escondida para haver uma janela só | Duas janelas; diagnóstico | `hw`, `hw-serial`, `d3d11` | não |
| `PS2X_GS_QUEUE_KB` | inteiro em KiB (`0` ou inválido = padrão); padrão 32768 (32 MiB) | Capacidade da fila de comandos entre o jogo e a thread do GS | Fila menor reduz a latência de exibição (o README do launcher cita 8192) e faz o jogo esperar mais cedo | `cpu-thread`, `hw` | `--queue-kb N` (256..262144) |
| `PS2X_GS_GIF_STATE` | começa com `0` = analisador antigo; padrão (desde 01/12/2026): com estado | Analisador de pacotes GIF com estado, como o hardware: uma tag cortada pelo fim do pacote continua no próximo pacote do mesmo caminho. `0` volta ao analisador sem estado, que perde o resto da tag | `0` é só para comparação: **muda a imagem** (reintroduz falhas visuais) | Todos (frontend do GS) | não |
| `PS2X_GS_FIELD_BOB` | `1` liga; padrão desligado (desde 01/12/2026) | No modo de campo (SMODE2 INT=1, FFMD=0) o backend de CPU mostra um campo só com as linhas dobradas ("bob"), como antes. Desligado, mostra o quadro inteiro ("weave"), igual ao `hw` | Só comparação; metade da resolução vertical e tremor de 1 linha | `cpu`, `cpu-thread`, `cpu-bands` (e o quadro do `hw` montado na CPU) | não |

### 3.1 Rasterizador em faixas (CPU)

| Variável | Valores e padrão | O que faz | Custo / efeito colateral | Backends | Launcher |
|---|---|---|---|---|---|
| `PS2X_GS_BANDS` | `N`, `auto`, `0`/`1` (sem faixas). Padrão: `auto` em `cpu-thread` e `cpu-bands`. `auto` = entre 2 e 8, `threads do host - 4` | Número de threads de trabalho do rasterizador em faixas | Mais threads de CPU ocupadas; a saída deve ser idêntica à serial (ver `PS2X_GS_BANDS_VERIFY`) | `cpu-thread`, `cpu-bands` (nunca no `hw`) | `--bands N\|auto\|off` (`off` exporta 0) |
| `PS2X_GS_BAND_ROWS` | inteiro; padrão `32` | Altura de cada faixa, em linhas | Ajuste fino de desempenho | `cpu-thread`, `cpu-bands` | não |
| `PS2X_GS_BANDS_VERIFY` | `0` (padrão), `1`, `2` | Verificador: desenha também no backend serial e compara. `1` = a cada apresentação; `2` = a cada desenho | **Lento** (trabalho em dobro ou mais). Só diagnóstico | `cpu-thread`, `cpu-bands` | não |
| `PS2X_GS_BANDS_VERIFY_FROM` | número de vsync; padrão `0` | Com `VERIFY=2`, só verifica por desenho a partir desse vsync | Só diagnóstico | `cpu-thread`, `cpu-bands` | não |
| `PS2X_GS_BANDS_SHADOW_FRESH` | basta existir | Diagnóstico do verificador: descarta o cache de textura do backend-sombra antes de cada desenho texturizado. Finalidade exata: **não verificado** | Lento; só com o verificador ligado | `cpu-thread`, `cpu-bands` | não |
| `PS2X_GS_BANDS_DEBUG` | basta existir | Registra em stderr (até 40 vezes) os desenhos pequenos que caíram no caminho serial e o motivo | Só diagnóstico | `cpu-thread`, `cpu-bands` | não |

### 3.2 Renderizador por hardware (`hw`, `hw-serial`)

| Variável | Valores e padrão | O que faz | Custo / efeito colateral | Launcher |
|---|---|---|---|---|
| `PS2X_GS_HW_CPUFRAME` | inteiro `N`; padrão `0` (desligado) | A cada `N` apresentações o backend também compõe o quadro na CPU e o devolve ao host (`1` = sempre) | **Lento**. Só para regressão: desde 01/12 as capturas `shot` saem da própria GPU sem isso | `--hw-cpuframe` (exporta `1`) |
| `PS2X_GS_HW_WORKERS` | `auto` ou inteiro 0..16; padrão `0` (desligado). `auto` = `min(4, núcleos/4)` | Threads de CPU que ajudam nos uploads de textura grandes | Padrão desligado porque a thread do GS ainda não é o gargalo no jogo (comentário do código) | `--hw-workers N` (0..64 no launcher; o runtime limita a 16) |
| `PS2X_GS_HW_PAR_MIN_KB` | inteiro em KiB (mínimo 1); padrão `8` | Tamanho mínimo de upload para repartir entre os workers | Ajuste fino; só com workers ligados | não |
| `PS2X_GS_HW_SLOWUPLOAD` | basta existir | Volta ao upload de textura do backend de referência (CPU) | Mais lento; rollback/comparação. O upload rápido também se desliga sozinho com `PS2X_GS_RECORD` | não |
| `PS2X_GS_HW_VERBOSE` | flag estrita | Imprime estatísticas `[gs-hw]` a cada 300 apresentações e os primeiros casos de blend não suportado ou feito por shader | Só diagnóstico (log) | não |
| `PS2X_GS_HW_SHOT_FULLRES` | diretório | Em cada captura lida da GPU, salva também `full_<n>.bmp` na resolução interna (a captura normal sai em 1x) | Só diagnóstico; arquivos grandes com escala alta | não |

### 3.3 Backend `d3d11` (antigo, "ROV")

Todas são chaves de depuração para comparar com a referência de CPU; nenhuma é exposta pelo launcher.

| Variável | Valores e padrão | O que faz |
|---|---|---|
| `PS2X_GS_GPU_DRAW` | `0`, `false`, `off`, `no` desligam; padrão ligado | Ligado: rasteriza na GPU. Desligado: "estágio 1", o quadro é feito na CPU e só exibido pela GPU |
| `PS2X_GS_GPU_MAXBATCH` | inteiro; padrão `0` (sem limite) | Fecha o lote a cada `N` primitivas |
| `PS2X_GS_GPU_VERIFY` | inteiro; padrão `0` | A cada `N` primitivas da GPU, desenha também na CPU e compara (lento) |
| `PS2X_GS_GPU_DOUBLE_Z` | flag estrita | Interpola o Z dos triângulos em `double`; o comentário do código registra resultado pior que `float` na cena medida |
| `PS2X_GS_GPU_HAZARD_LOG` | inteiro; padrão `0` | Imprime os primeiros `N` conflitos de textura ("hazards") |
| `PS2X_GS_GPU_FMA` | bits: 1 = interpolação de atributos fundida, 2 = pesos de aresta fundidos; padrão `0` | Variações da matemática dos triângulos |
| `PS2X_GS_GPU_MASK` | máscara (aceita `0x`): 1 sprite sem textura, 2 sprite com textura, 4 triângulo sem textura, 8 triângulo com textura; padrão: todas | Quais classes de primitiva vão para a GPU |

## 4. Threads e VU

| Variável | Valores e padrão | O que faz | Custo / efeito colateral | Backends | Launcher |
|---|---|---|---|---|---|
| `PS2X_THREADS` | o runtime liga a thread da VU1 se o valor **contém** `vu` ou `all`; padrão desligado | VU1 e árbitro do GIF numa thread própria, alimentada por um anel de mensagens | **Experimental.** O launcher também aceita `vu-verify` e `iop`: no código atual `vu-verify` se comporta como `vu` (contém "vu") e para `iop` não achamos leitor no `ps2xRuntime`: **não verificado** | Todos | `--threads off\|vu\|vu-verify\|iop` (`off` não exporta e anula o `[run.env]`) |
| `PS2X_VU_THREAD_RING_MB` | inteiro 1..1024; padrão `32` | Tamanho do anel EE -> VU1, em MiB | Memória; anel cheio faz o EE esperar | Todos, com `PS2X_THREADS=vu` | não |
| `PS2X_VU_THREAD_LOCKSTEP` | basta existir | O EE espera a thread da VU1 esvaziar o anel depois de cada mensagem (execução em passo travado) | Anula o ganho da thread; só para isolar bugs de concorrência | idem | não |
| `PS2X_VU_VSYNC_SYNC` | `full`; qualquer outro valor = padrão | Padrão: no vblank a VU1 pode ficar até um vsync atrás do EE. `full`: o EE esvazia o anel em todo vblank | `full` é mais lento e mais conservador | idem | não |
| `PS2X_VU1_NATIVE` | começa com `0` = interpretador; padrão ligado | Executor nativo dos microprogramas da VU1 | `0` é mais lento; serve de referência/rollback. O modo escolhido é impresso em stderr | Todos | não |

## 5. Cache de arquivos (VFS)

Nenhuma depende do backend. Só `PS2X_VFS_CACHE_MB` é exposta pelo launcher.

| Variável | Valores e padrão | O que faz | Custo / efeito colateral | Launcher |
|---|---|---|---|---|
| `PS2X_VFS_CACHE_MB` | MiB; `0` desliga; padrão automático: 1/4 da RAM livre, entre 64 e 4096 MiB | Orçamento do cache em RAM dos arquivos do jogo | Usa RAM; `0` volta à leitura direta do disco | `--vfs-cache-mb N` (0..16384; ausente = automático) |
| `PS2X_VFS_CACHE_BLOCK_KB` | 64..16384 KiB; padrão `1024` (fora da faixa: ignorado) | Tamanho do bloco do cache | Ajuste fino | não |
| `PS2X_VFS_PRELOAD_MB` | MiB; padrão `16`; `0` desliga | Arquivos até esse tamanho são carregados inteiros ao abrir | Mais RAM e leitura antecipada | não |
| `PS2X_VFS_CACHE_SKIP` | lista separada por vírgula de **prefixos** de nome de arquivo (sem diferenciar maiúsculas); padrão `MOV`. Definir a variável substitui a lista | Arquivos cujo nome começa com um dos prefixos não passam pelo cache (fluxos, como vídeo) | Valor vazio remove a exceção padrão | não |
| `PS2X_VFS_CACHE_LOG` | qualquer valor não vazio que não comece com `0` | Registra a configuração e as estatísticas `[vfs-cache]` (acertos, faltas, MiB servidos) | Só log | não |

## 6. Pad virtual e capturas

| Variável | Valores e padrão | O que faz | Custo / efeito colateral | Backends | Launcher |
|---|---|---|---|---|---|
| `PS2X_PAD_SCRIPT` | caminho de um script | Arma o gamepad virtual: uma linha por passo, `<quadro> <botões> [lx ly rx ry]`, `<quadro> quit` ou `<quadro> shot [nome]`. Formato completo no cabeçalho de `include/ps2_virtual_pad.h` | Substitui a entrada do jogador; script inválido é rejeitado com aviso `[pad]` | Todos | `--pad-script ARQ` |
| `PS2X_PAD_CLOCK` | `guest` (padrão) ou `host`; inválido: aviso e `guest` | O que `<quadro>` conta: vsyncs emulados (tempo do jogo, reproduz o mesmo estado em qualquer velocidade) ou quadros apresentados pelo host (comportamento antigo) | Com `guest`, os passos são conferidos uma vez por quadro do host. Ignorada com `PS2X_GUEST_CLOCK_ONLY=1` (aí vale o vsync exato) | Todos | não |
| `PS2X_SHOT_DIR` | diretório; padrão `shots` | Onde os `shot` do script são salvos (`<nome>.png`, RGBA8, resolução nativa) | Cria o diretório. O filtro CRT nunca entra nas capturas. No `hw` a captura é lida da GPU | Todos | `--shot-dir DIR` |

## 7. Filtros (pós-processamento)

O filtro CRT vale só para a apresentação (janela): não toca o GS/VRAM, nem as capturas, nem a regressão. É aplicado na janela do host (renderizadores de CPU) e na janela do `hw` (build com `PS2X_HW_POSTFX`). No `d3d11`: **não verificado**. `F9` liga/desliga com o jogo aberto. Projeto: `<jogo>/docs/postfx-crt.md`.

| Variável | Valores e padrão | O que faz | Launcher |
|---|---|---|---|
| `PS2X_POSTFX_CRT` | desligado: ausente, `0`, `off`, `false`, `no`. Médio: `1`, `on`, `true`, `medio`, `medium`, `media`. `suave`/`soft`. `forte`/`strong`. Inválido: aviso `[postfx]` e desligado | Liga o filtro e escolhe o nível | `--crt [NÍVEL]` (`off` exporta 0; sem valor = `medio`) |
| `PS2X_POSTFX_CRT_STRENGTH` | 0..100; valores `<= 1` são fração (`1` = 100 %), acima de 1 são percentual; padrão 100 % | Escala a intensidade dos efeitos do nível | `--crt-strength P` (exporta fração `0.00..1.00`) |
| `PS2X_POSTFX_CRT_MASK` | `grille`/`aperture` (padrão), `slot`, `off`/`0`/`none` | Tipo da máscara de fósforo | não |
| `PS2X_POSTFX_CRT_LINES` | 1..2048; padrão: derivado da altura do quadro (240/288 ficam; 448..576 caem à metade) | Força o número de linhas de varredura | não |

## 8. Medição

| Variável | Valores e padrão | O que faz | Custo / efeito colateral | Backends | Launcher |
|---|---|---|---|---|---|
| `PS2X_FPS_LOG` | caminho de CSV; vazio = sem CSV | Uma linha por segundo: `t_s,fps,avg_ms,max_ms,guest_vsync_hz,game_fps`. O resumo no stdout (média, 1 % low, percentis, % de tempo real) sai com ou sem CSV | Desprezível | Todos | `--fps-log ARQ` |
| `PS2X_OVERLAY` | qualquer valor não vazio que não comece com `0` | Contador na tela: `FPS` (imagens novas do jogo por segundo, quando o jogo informa; senão apresentações do host) e `VSYNC` (Hz do relógio emulado) | Só na janela; desenhado pela janela do host (CPU) e pelo apresentador do `hw`. No `d3d11`: **não verificado** | `cpu*`, `hw`, `hw-serial` | `--overlay` |
| `PS2X_HEARTBEAT` | qualquer valor não vazio liga (inclusive `0`) | A cada 60 quadros do host: linha `[hb]` (pc, ra, sp, registradores de display, vsync, contadores de DMA/GIF/GS/VIF), `[hb-thr]` por thread do guest, `[hb-pad]` e `[hb-irq]` | Só log (algumas linhas por segundo) | Todos | `--heartbeat` (também ligado por `--peek`) |
| `PS2X_PEEK` | lista `0xEND[,0xEND...]` (decimal também é aceito) | Imprime as palavras de 32 bits desses endereços da RAM do guest na linha `[hb-peek]` | Só aparece com `PS2X_HEARTBEAT` ligado | Todos | `--peek LISTA` |
| `PS2X_THREAD_STATS` | `1` liga (primeiro caractere) | Contadores do desenho de threads (leituras do EE na memória da VU1, VIF1, CSR, bytes por anel), impressos a cada 10 s e ao encerrar | Um desvio previsível por ponto de contagem quando desligado; não muda o comportamento | Todos | não |
| `PS2X_PROFILE_SECONDS` | segundos (decimal); padrão `0` (desligado) | Amostrador: suspende a thread do jogo a cada ~1 ms, lê o ponteiro de instrução e grava o histograma de endereços. Resolver com `tools/resolve_profile.py` e o `.map` do linker | Só Windows. Perturba pouco, mas suspende a thread: não medir FPS na mesma corrida | Todos | não |
| `PS2X_PROFILE_DELAY` | segundos; padrão `20` | Aquecimento antes de amostrar (menus, carregamento) | — | Todos | não |
| `PS2X_PROFILE_OUT` | caminho; padrão `ps2_profile.txt` | Arquivo do histograma | — | Todos | não |
| `PS2X_PROFILE_THREAD` | `vu`; outro valor = thread do jogo | Amostra a thread da VU1 em vez da do jogo | Exige `PS2X_THREADS=vu`; sem ela, aviso `[profile]` e nada é amostrado | Todos | não |
| `PS2X_GUEST_PROFILE` | período em segundos (> 0); padrão desligado | Perfil de chamadas do guest: a cada período grava uma janela com os endereços de função mais chamados | Aloca contadores e conta chamadas; custo exato **não verificado** | Todos | não |
| `PS2X_GUEST_PROFILE_OUT` | caminho; padrão `ps2_guest_profile.txt` | Arquivo do perfil do guest | — | Todos | não |
| `PS2X_GS_FEATURES` | flag estrita | Contador de recursos do GS por desenho (classes de primitiva, blend, alvos, estimativa de pixels), impresso nas apresentações e ao encerrar | Custo por desenho. Mora no backend de CPU; com `hw`/`d3d11`: **não verificado** | `cpu*` | não |
| `PS2X_GS_STREAM_HASH` | caminho | Hash de tudo o que entra no frontend do GS, uma linha por vsync: `<vsync> <hash> <itens> <bytes>`. Oráculo da divisão em threads: a corrida com threads tem de gerar o mesmo arquivo que a serial | Determinístico **só com `PS2X_GUEST_CLOCK_ONLY=1`**. Custo de hash por pacote | Todos | não |

## 9. Diagnóstico e gravadores

Nenhuma destas deve ficar ligada ao medir desempenho. Só `PS2X_MISSING_LOG` é exposta pelo launcher.

| Variável | Valores e padrão | O que faz | Observações |
|---|---|---|---|
| `PS2X_GS_DEBUG` | ver observações | Chave com três usos: (a) estatísticas da thread do GS (`cpu-thread`, `hw`); (b) camada de depuração do D3D11 (`hw`, `hw-serial`, `d3d11`); (c) aviso `[gs:gif] truncated tag` para tags GIF cortadas | (a) e (b) são flag estrita (`1`, `true`, `yes`, `on`). (c) liga com a variável definida: número > 1 = quantos avisos imprimir, senão 20 (depois, 1 a cada 1000). `PS2X_GS_DEBUG=50` liga só (c). A camada de depuração do D3D11 é lenta |
| `PS2X_GS_DUMP_VSYNC` | número de vsync | A partir desse vsync, grava até 20000 desenhos em texto (primitiva, alvos, textura, testes, vértices). Enquanto a janela está aberta, outros rastreadores (VIF, VU1, tags GIF) também registram | Arquivo grande; lento |
| `PS2X_GS_DUMP_OUT` | caminho; padrão `gs_dump.txt` | Arquivo do dump de desenhos e do rastro de tags GIF | — |
| `PS2X_GS_TRACE_PX` | `fbp:x,y;fbp:x,y` (`fbp` em hexadecimal) | Durante a janela do `PS2X_GS_DUMP_VSYNC`, registra cada mudança dos pixels CT32 vigiados e o desenho que a causou | Força flush e sincronização do backend a cada desenho: **muito lento** |
| `PS2X_GS_TRACE_PX_OUT` | caminho; padrão `gs_px.txt` | Arquivo do rastro de pixels | — |
| `PS2X_GS_RECORD` | caminho | Gravador de comandos do backend de CPU, para reprodução fora do jogo (harness `gsreplay`, ver `<jogo>/docs/gs-raster-cpu.md`) | Desliga o upload rápido do `hw`. Com faixas o gravador só vê as transferências (nota do doc do jogo). Formato do arquivo: **não verificado** aqui |
| `PS2X_GS_RECORD_VSYNC` | número de vsync; padrão `0` | Começa a gravar na primeira apresentação com vsync >= esse valor | — |
| `PS2X_GS_RECORD_PRESENTS` | inteiro (mínimo 1); padrão `1` | Quantas apresentações gravar antes de fechar o arquivo | — |
| `PS2X_VU1_RECORD` | caminho | Grava chamadas da VU1 (estado, código, dados) para o harness `tests/vu1_replay`, que confere se mudanças no interpretador mantêm a saída idêntica | Formato do arquivo: **não verificado** aqui |
| `PS2X_VU1_RECORD_VSYNC` | número de vsync; padrão `0` | Só grava a partir desse vsync | — |
| `PS2X_VU1_RECORD_COUNT` | inteiro; padrão `4000` | Quantas chamadas gravar | — |
| `PS2X_VU1_WATCH_QW` | índice de qword; padrão desligado | Registra em stderr (`[vu1-watch]`) as mudanças desse qword da memória de dados da VU1: pelos UNPACK do VIF1 e entre/dentro das chamadas da VU1 | A parte "entre chamadas" está no caminho da thread da VU1 (`PS2X_THREADS=vu`) |
| `PS2X_VU1_WATCH_FROM` | número de vsync; padrão `0` | Só conta os relatos do item acima a partir desse vsync | — |
| `PS2X_MEMWATCH` | lista `0xEND[,0xEND...]` (hexadecimal) | Uma thread vigia palavras da RAM do guest; na mudança, suspende a thread do jogo e registra valor antigo/novo, RIP do host e último pc do guest | Só Windows. Laço apertado: ocupa um núcleo |
| `PS2X_MISSING_LOG` | caminho | Acrescenta uma linha por destino de desvio/handler **único** sem função recompilada (`0xALVO tipo source=0xORIGEM`), para corrigir todos numa passada | Launcher: `--missing-log ARQ` |
| `PS2X_GAME_LOG` | basta existir | Imprime o `printf`/`scePrintf` do próprio jogo, mesmo em build sem logs do runtime | Até 50000 linhas |
| `PS2X_MPEG_TRACE` | basta existir | Liga os rastros do stub de MPEG e de chamadas relacionadas (streaming do CD, heap do IOP) sem o build de logs agressivos | Só log |
| `PS2X_SEMA_TRACE` | basta existir | Registra chamadas de semáforo (id, pc, ra): as 40 primeiras por (operação, id) e depois um resumo a cada 2000 | Só log |
| `PS2X_RPC_WATCH` | endereço do guest em hexadecimal | Registra (`[rpc-watch]`) toda cópia de RPC que cai nesse endereço, com a chamada que está sendo atendida | Só log |

## 10. O que o launcher expõe (resumo)

Fonte: `launcher-rs/src/run.rs` e `launcher-rs/README.md`.

| Opção do `ps2launch` | Variável |
|---|---|
| `--renderer` | `PS2X_GS` |
| `--internal-scale` | `PS2X_GS_SCALE` (só `hw`/`hw-serial`) |
| `--bands` | `PS2X_GS_BANDS` (só `cpu-thread`/`cpu-bands`) |
| `--queue-kb` | `PS2X_GS_QUEUE_KB` |
| `--vsync` | `PS2X_GS_VSYNC` |
| `--hw-cpuframe` | `PS2X_GS_HW_CPUFRAME=1` (só `hw`/`hw-serial`) |
| `--hw-workers` | `PS2X_GS_HW_WORKERS` (só `hw`/`hw-serial`) |
| `--threads` | `PS2X_THREADS` |
| `--crt`, `--crt-strength` | `PS2X_POSTFX_CRT`, `PS2X_POSTFX_CRT_STRENGTH` |
| `--vfs-cache-mb` | `PS2X_VFS_CACHE_MB` |
| `--fps` / `--fps-limit` | `PS2X_TARGET_FPS` |
| `--video-hz` (ou o padrão do `game.toml`) | `PS2X_VIDEO_HZ` |
| `--game-fps` | `PS2X_GAME_FPS` (seção 11) |
| `--overlay` | `PS2X_OVERLAY=1` |
| `--heartbeat`, `--peek` | `PS2X_HEARTBEAT=1`, `PS2X_PEEK` |
| `--pad-script`, `--shot-dir`, `--fps-log`, `--missing-log` | `PS2X_PAD_SCRIPT`, `PS2X_SHOT_DIR`, `PS2X_FPS_LOG`, `PS2X_MISSING_LOG` (caminhos absolutos) |
| `--widescreen` | `PS2X_WIDESCREEN=1` (**sem leitor no runtime**, seção 12) |

Qualquer outra variável deste documento pode ir no `[run.env]` do `game.toml` do jogo ou ser definida no ambiente antes de chamar o launcher (o ambiente do processo vence o `launcher.cfg` e o `game.toml`).

## 11. Específicas de jogo

Vivem no arquivo de overrides de cada jogo, não no runtime genérico. Hoje só há o de um jogo.

| Variável | Onde | Valores e padrão | O que faz | Custo / efeito colateral | Launcher |
|---|---|---|---|---|---|
| `PS2X_GAME_FPS` | **só ghost_pc** (`src/lib/ghost_overrides.cpp`) | exatamente `60` liga; qualquer outro valor (ou ausente) = intervalo original do jogo | Pede 1 vblank por quadro do jogo (o original usa 2), de modo que o jogo desenhe 60 imagens novas por segundo se o host acompanhar; o passo de tempo se ajusta sozinho | **Experimental.** Exige `PS2X_VIDEO_HZ=60`; com outro valor é ignorada com aviso. Pede um PC rápido. Detalhes em `ghost_pc/docs/frame-pacing.md` | `--game-fps 30\|60` |
| `PS2X_GHOST_NATIVE` | **só ghost_pc** (`ghost_overrides.cpp` + `ps2_native_localized*.h`) | `0` desliga; padrão ligado (se o `.inc` gerado existir) | Instala as cópias "localizadas" das funções de colisão (`FUN_001bf940`, `FUN_001bf590` e fragmentos), geradas por `tools/localize_guest_functions.py`: mesmas instruções, registradores do guest em variáveis locais | Resultado idêntico por construção (oráculo igual); ~1,9x mais rápidas | não |
| `PS2X_GHOST_NATIVE_VERIFY` | **só ghost_pc** | `1` = compara registradores, páginas escritas e scratchpad; `full` = toda a RDRAM | O jogo roda o original e a cópia roda numa sombra; divergência imprime `[ghost_native] VERIFY DIVERGENCE` e um resumo no fim | Lento (`full` muito lento); só validação. `PS2X_GHOST_NATIVE_VERIFY_EVERY=N` verifica 1 a cada N | não |

Também **só ghost_pc**: com `PS2X_VIDEO_HZ=60` (o padrão do runtime), o mesmo arquivo troca a rotina de temporização de vídeo do jogo pelo caminho de 60 Hz do próprio jogo, para ele não rodar 20 % rápido. Não é uma variável nova, é um efeito de `PS2X_VIDEO_HZ` específico desse jogo.

## 12. Fora do `ps2xRuntime` e nomes sem leitor

| Nome | Situação |
|---|---|
| `PS2X_WIDESCREEN` | Exportada pelo launcher (`--widescreen`), mas **não é lida** em nenhum ponto do runtime: planejada, sem efeito |
| `PS2X_IOP_IDLE_FASTPATH` | Lida pelo emulador do IOP (`ps2xIOP/src/emulator/iop_emulator.cpp`), não pelo `ps2xRuntime`. Começa com `0` = desliga o atalho de espera ociosa do IOP; padrão ligado. Serve de A/B no mesmo binário |
| `PS2X_REPLAY_MPG_EVERY`, `PS2X_REPLAY_MPG_BYTES` | Lidas só pelo harness de teste `ps2xRuntime/tests/vu1_replay`, não pelo jogo. Significado exato: **não verificado** |
| `PS2X_GS_D3D11`, `PS2X_GS_HW_D3D11` | Aparecem no código, mas são nomes de classe de janela do Windows, não variáveis de ambiente |
| `PS2X_THREADS_VERIFY`, `PS2X_THREADS_LOCKSTEP` | Citadas em docs de projeto do jogo; **sem leitor** no código atual (o equivalente existente é `PS2X_VU_THREAD_LOCKSTEP`) |
| `PS2X_ENABLE_*`, `PS2X_BUILD_*`, `PS2X_RUNNER_OPT`, `PS2X_STACK_RESERVE_MB`, `PS2X_VU0_MAC_SCALAR`, `PS2X_VU1_NATIVE_STATS`, `PS2X_HAS_GS_GPU`, `PS2X_HW_POSTFX` | Opções de **compilação** (CMake ou macros), não variáveis de ambiente: fora do escopo deste documento |

## 13. Pontos "não verificado" (lista única)

1. `PS2X_THREADS=iop` e `vu-verify`: o launcher oferece, mas no `ps2xRuntime` só há o teste por "contém `vu` ou `all`".
2. `PS2X_TARGET_FPS`: efeito sobre o ritmo da janela própria do `hw`/`d3d11` (só o `SetTargetFPS` do laço da janela do host foi conferido).
3. `PS2X_OVERLAY` e filtro CRT no backend `d3d11`.
4. `PS2X_GS_FEATURES` com `hw`/`d3d11`.
5. `PS2X_GS_BANDS_SHADOW_FRESH`: finalidade exata.
6. `PS2X_GUEST_PROFILE`: custo em desempenho.
7. Formato dos arquivos de `PS2X_GS_RECORD` e `PS2X_VU1_RECORD`.
8. `PS2X_REPLAY_MPG_EVERY` / `PS2X_REPLAY_MPG_BYTES`: significado.

## 14. Como atualizar

Dentro de `<jogo>/work/ps2recomp_game/ps2xRuntime`, liste os nomes entre aspas e confira o contexto de cada uso novo:

```
grep -rhoE '"PS2X_[A-Z0-9_]+"' src include | sort -u
```

Ao acrescentar uma variável no runtime, acrescente a linha aqui na mesma sessão (nome, valores, padrão, custo, backend) e, se o launcher passar a exportá-la, na seção 10.
