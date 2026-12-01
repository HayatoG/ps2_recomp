# ps2_recomp

> **Estudo de caso / Case study**
>
> **PT-BR:** este projeto é apenas um estudo de caso, uma pesquisa pessoal sobre recompilação estática e engenharia reversa, e não um produto. O desenvolvimento só continuará no meu tempo disponível, quando possível: sem prazos, sem garantia de conclusão e sem suporte.
>
> **EN:** this project is only a case study, personal research into static recompilation and reverse engineering, not a product. Development will only continue in my available time, when possible: no deadlines, no guarantee of completion and no support.

> Repositório `HayatoG/ps2_recomp` (a pasta local se chama `ps2decomp`). Não confundir com o **PS2Recomp** de terceiros (ran-j, GPL-3.0), que usamos como ferramenta em `third_party/`.

Base genérica de ferramentas, regras e método para **decompilar e portar jogos de PS2 para PC** (recompilação estática do MIPS R5900 + runtime). Cada jogo vive em **seu próprio repositório** dentro de uma pasta com o mesmo nome (ex.: `ghost_pc/`, que não é versionada aqui).

> **Repositório público.** Não contém jogo algum: nenhum ISO, ELF, texturas, áudio ou vídeo. O projeto exige o **dump original do próprio usuário** e valida serial e hash antes de rodar.

## Conteúdo
| Pasta/arquivo | O quê |
|---|---|
| `AGENTS.md` | Regras do projeto, delegação por modelo, coordenação entre sessões, convenções |
| `launcher-rs/` | Launcher em Rust (`ps2launch` CLI e `ps2launch-gui`): valida o dump, extrai o necessário e inicia o port. Ver `launcher-rs/README.md` |
| `launcher/` | `ps2launcher.py`, o protótipo em Python do launcher |
| `tools/` | Ferramentas genéricas: ISO (`extract_iso.py`), contêiner `fpk`, `V3a`/LHA, texturas `zim`, módulos IOP, scripts do Ghidra (`tools/ghidra/`), ciclo de recompilação, build (`build.ps1`), medição (`perf_run.ps1`), gráficos e regressão de imagem |
| `docs/` | **[Guia de port](docs/porting-playbook.md)** (do dump ao jogo rodando, para qualquer jogo), [Arquitetura](docs/ARCHITECTURE.md), ferramentas instaladas, projetos similares, aspectos legais |
| `docs/runtime-env.md` | [Variáveis de ambiente `PS2X_*` do runtime](docs/runtime-env.md): valores, padrão, custo, backend e o que o launcher expõe |
| `roteiro-video.md` | Roteiro de um vídeo de aprendizado sobre o processo, com o porquê de cada decisão |

## Fluxo (resumo)
0. Criar o esqueleto de um jogo novo: `.	ools
ew_game.ps1 -Dir <jogo> -Name "<Nome>" -Serial SLUS_123.45 -Region NTSC-U -GitInit` (passo a passo completo em [`docs/porting-playbook.md`](docs/porting-playbook.md)).
1. Colocar o dump no diretório do jogo e validar:
   ```
   cargo build --release --features gui --manifest-path launcher-rs\Cargo.toml
   launcher-rs\target\release\ps2launch.exe verify --game <jogo>
   ```
2. Extrair o ELF e os módulos, analisar no Ghidra (extensão R5900) e exportar para o PS2Recomp.
3. Recompilar, sincronizar o C++ gerado, compilar o runtime (sem LTCG) com `tools\build.ps1` e rodar com `ps2launch run` (pad virtual e capturas de tela opcionais).

O passo a passo de um jogo está no repositório dele (`<jogo>/patches/README.md`: commit base do PS2Recomp, patches e build).

## Licenças e terceiros
- O código gerado e o runtime derivam do **PS2Recomp** (GPL-3.0), clonado em `third_party/` (não versionado). Os patches ficam no repositório de cada jogo.
- Ferramentas usadas: Ghidra, `ghidra-emotionengine-reloaded` (Apache-2.0), radare2, entre outras listadas em `docs/tools.md`.

## Licença

GPL-3.0 (ver `LICENSE`), pois o runtime e os patches derivam do PS2Recomp. Direitos autorais do jogo ficam com os titulares; nada do jogo é versionado. Detalhes e checklist de publicação em `docs/LEGAL.md`.
