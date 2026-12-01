//! CLI do launcher: `ps2launch <info|verify|extract|run> [--game DIR] [--iso ARQ] [opcoes]`.
use ps2launch::options;
use ps2launch::settings::{self, Settings};
use ps2launch::{assets, config::GameConfig, dump, err, error, error::Result, hw, info, log, run, warn};
use std::path::PathBuf;
use std::process::ExitCode;

const HELP: &str = "\
ps2launch - launcher leve para ports PS2 (regras 4-6: exige o dump original, valida, loga)

USO:
    ps2launch <comando> [opcoes] [-- args do runtime]

COMANDOS:
    info      mostra a configuracao lida do game.toml
    verify    valida o dump (serial + sha256 do ELF); com --deep, rehash dos arquivos extraidos
    hashes    imprime o bloco [[dump.file]] (tamanho + sha256) do manifesto, para o game.toml
    extract   extrai os dados do disco para <jogo>/work (atomico, com manifesto)
    run       valida, extrai o que falta e inicia o port

OPCOES:
    --game DIR        diretorio do jogo, com game.toml (padrao: .)
    --iso ARQ         caminho do dump (padrao: procura iso_glob em DIR)
    --force           refaz a extracao mesmo que os arquivos existam
    --deep            (verify) confere o hash de todos os arquivos extraidos
  Opcoes do comando run:
    --fps N           limite de FPS (0 = ilimitado)
    --pad-script ARQ  script do gamepad virtual
    --fps-log CSV     grava o FPS por segundo
    --shot-dir DIR    pasta dos PNG do comando 'shot' do pad virtual
    --missing-log ARQ registra alvos de desvio sem funcao gerada
    --renderer R      desenho (PS2X_GS), veja a tabela abaixo (padrao do perfil recomendado: hw)
    --internal-scale N  resolucao interna do renderer hw, 1..8 (PS2X_GS_SCALE; padrao 1)
    --crt [NIVEL]     filtro CRT: off | suave | medio | forte (sem NIVEL = medio; F9 liga/desliga no jogo)
    --crt-strength P  forca do CRT em % (0..100; PS2X_POSTFX_CRT_STRENGTH)
    --bands N|auto|off  faixas de rasterizacao (PS2X_GS_BANDS; so cpu-thread/cpu-bands)
    --queue-kb N      fila do GS em KiB (PS2X_GS_QUEUE_KB; 8192 = menor latencia de exibicao)
    --hw-cpuframe     capturas de tela no hw (PS2X_GS_HW_CPUFRAME=1; so para capturas/regressao; lento)
    --threads MODO    threads experimentais: off | vu | vu-verify | iop (PS2X_THREADS; em desenvolvimento)
    --hw-workers N    threads de trabalho do hw, 0 desliga (PS2X_GS_HW_WORKERS; so hw; ausente = auto)
    --fps-limit N     igual a --fps (0 = ilimitado: gasta uma thread do driver)
    --vfs-cache-mb N  cache do VFS em MiB (PS2X_VFS_CACHE_MB; 0 desliga; ausente = automatico)
    --widescreen      reservado (PS2X_WIDESCREEN=1): planejado, ainda sem efeito
    --vsync           sincronia vertical (hw, hw-serial e d3d11)
    --overlay         contador de FPS na tela (PS2X_OVERLAY; so na janela)
    --fullscreen      tela cheia sem borda (PS2X_FULLSCREEN; so hw; Alt+Enter ou F11 alternam)
    --video-hz N      frequencia do video emulado: 50 | 60 (PS2X_VIDEO_HZ; padrao do jogo)
    --game-fps N      quadros por segundo do jogo: 30 | 60 (PS2X_GAME_FPS; 60 experimental)
    --heartbeat       uma linha por segundo com o estado do guest (diagnostico)
    --peek 0xA,0xB    enderecos do guest no heartbeat
    --timeout S       encerra o jogo apos S segundos
    -h, --help        esta ajuda

RENDERIZADORES (--renderer / renderer =):
    hw          GS por hardware D3D11 em thread propria, o mais rapido (30 quadros/s na cena 3D
                com video a 60 Hz). Se nao iniciar, o log do jogo traz '[gs-hw] ... using cpu'
                (o launcher avisa) -> use cpu-thread.
    cpu-thread  GS em thread + rasterizacao em faixas; alternativa segura, mais lenta.
    cpu         CPU serial puro; referencia para comparar imagens, lento.
    avancado:   cpu-bands (faixas sem thread de GS), d3d11 (backend ROV, lento), hw-serial
                (hw na thread do jogo). Sinonimos: cpu-serial = cpu, hw-thread = hw.
    Perfis: recommended = hw, escala 1, CRT off, cache auto; deck = cpu-thread; original = cpu.

PREFERENCIAS:
    <jogo>/launcher.cfg (chave = valor), gerado comentado na primeira execucao e editado pela
    janela (ps2launch-gui). Precedencia: linha de comando > ambiente (variaveis PS2X_* ja
    definidas) > launcher.cfg > game.toml.
";

struct Cli {
    command: String,
    game: PathBuf,
    iso: Option<PathBuf>,
    force: bool,
    deep: bool,
    run: run::RunOptions,
}

fn next_value(args: &mut impl Iterator<Item = String>, flag: &str) -> Result<String> {
    args.next().ok_or_else(|| err!("{flag} precisa de um valor"))
}

fn parse(argv: Vec<String>) -> Result<Option<Cli>> {
    let mut it = argv.into_iter().peekable();
    let mut cli = Cli {
        command: String::new(),
        game: PathBuf::from("."),
        iso: None,
        force: false,
        deep: false,
        run: Default::default(),
    };
    while let Some(a) = it.next() {
        match a.as_str() {
            "-h" | "--help" => return Ok(None),
            "--game" => cli.game = next_value(&mut it, &a)?.into(),
            "--iso" => cli.iso = Some(next_value(&mut it, &a)?.into()),
            "--force" => cli.force = true,
            "--deep" => cli.deep = true,
            "--fps" | "--fps-limit" => cli.run.fps = Some(next_value(&mut it, &a)?.parse().map_err(|_| err!("{a} espera um inteiro"))?),
            "--pad-script" => cli.run.pad_script = Some(next_value(&mut it, &a)?),
            "--fps-log" => cli.run.fps_log = Some(next_value(&mut it, &a)?),
            "--shot-dir" => cli.run.shot_dir = Some(next_value(&mut it, &a)?),
            "--missing-log" => cli.run.missing_log = Some(next_value(&mut it, &a)?),
            "--heartbeat" => cli.run.heartbeat = true,
            "--renderer" => cli.run.renderer = Some(options::validate_renderer(&next_value(&mut it, &a)?)?),
            "--internal-scale" => cli.run.internal_scale = Some(options::parse_scale(&next_value(&mut it, &a)?)?),
            "--crt" => {
                // Valor opcional: so consome o proximo argumento se for um nivel valido.
                let level = it.next_if(|n| options::Crt::parse(n).is_some());
                cli.run.crt = Some(level.map_or(Ok(options::Crt::Medio), |l| options::parse_crt(&l))?);
            }
            "--vfs-cache-mb" => cli.run.vfs_cache_mb = Some(options::parse_cache_mb(&next_value(&mut it, &a)?)?),
            "--widescreen" => cli.run.widescreen = true,
            "--crt-strength" => cli.run.crt_strength = Some(options::parse_crt_strength(&next_value(&mut it, &a)?)?),
            "--bands" => cli.run.bands = Some(options::parse_bands(&next_value(&mut it, &a)?)?),
            "--queue-kb" => cli.run.queue_kb = Some(options::parse_queue_kb(&next_value(&mut it, &a)?)?),
            "--hw-cpuframe" => cli.run.hw_cpuframe = true,
            "--threads" => cli.run.threads = Some(options::parse_threads(&next_value(&mut it, &a)?)?),
            "--hw-workers" => cli.run.hw_workers = Some(options::parse_hw_workers(&next_value(&mut it, &a)?)?),
            "--vsync" => cli.run.vsync = Some(true),
            "--overlay" => cli.run.overlay = true,
            "--fullscreen" => cli.run.fullscreen = true,
            "--video-hz" => cli.run.video_hz = Some(options::parse_video_hz(&next_value(&mut it, &a)?)?),
            "--game-fps" => cli.run.game_fps = Some(options::parse_game_fps(&next_value(&mut it, &a)?)?),
            "--peek" => cli.run.peek = Some(next_value(&mut it, &a)?),
            "--timeout" => cli.run.timeout_secs = Some(next_value(&mut it, &a)?.parse().map_err(|_| err!("--timeout espera um numero"))?),
            "--" => {
                cli.run.extra_args = it.by_ref().collect();
            }
            s if s.starts_with('-') => return Err(err!("opcao desconhecida: {s} (veja --help)")),
            _ if cli.command.is_empty() => cli.command = a,
            _ => return Err(err!("argumento inesperado: {a}")),
        }
    }
    if cli.command.is_empty() {
        return Ok(None);
    }
    Ok(Some(cli))
}

fn execute(cli: Cli) -> Result<i32> {
    let game = std::path::absolute(&cli.game)?;
    let cfg = GameConfig::load(&game)?;
    log::init(&game.join("logs"));
    info!("jogo: {} ({})", cfg.name, cfg.serial);
    if cli.command == "info" {
        info!("work={} extrair={:?} executavel={:?}", cfg.work_dir.display(), cfg.extract_files, cfg.run_executable);
        info!("hardware: {}", hw::detect(true).summary());
        return Ok(0);
    }
    if cli.command == "hashes" {
        assets::print_known_table(&cfg)?;
        return Ok(0);
    }
    if !matches!(cli.command.as_str(), "verify" | "extract" | "run") {
        return Err(err!("comando desconhecido: {} (veja --help)", cli.command));
    }
    // launcher.cfg (gerado na primeira vez): flags vencem o cfg, que vence o padrao.
    let (settings, warnings) = Settings::load_or_create(&game)?;
    for w in warnings {
        warn!("{}: {w}", settings::FILE_NAME);
    }
    let mut cli = cli;
    settings.apply(&mut cli.run);
    let iso_choice = cli.iso.clone().or_else(|| settings.iso.clone());
    let iso = dump::find_iso(&cfg, iso_choice.as_deref())?;
    dump::verify(&cfg, &iso)?;
    dump::verify_sizes(&cfg, &iso)?;
    match cli.command.as_str() {
        "verify" => {
            if cli.deep {
                assets::verify_deep(&cfg)?;
                assets::check_known_hashes(&cfg)?;
            }
            Ok(0)
        }
        "extract" => {
            assets::extract(&cfg, &iso, cli.force)?;
            Ok(0)
        }
        _ => {
            assets::extract(&cfg, &iso, cli.force)?;
            report_hardware(&cli.run);
            run::run(&cfg, &cli.run)
        }
    }
}

/// Registra RAM/VRAM e avisa (sem bloquear) se a escala ou o cache pedirem mais que o disponivel.
fn report_hardware(o: &run::RunOptions) {
    let heavy = o.internal_scale.is_some_and(|s| s > 2) || o.vfs_cache_mb.is_some_and(|c| c >= options::CACHE_LARGE_MB);
    let h = hw::detect(heavy);
    info!("hardware: {}", h.summary());
    for w in h.warnings(o.internal_scale, o.vfs_cache_mb) {
        warn!("{w}");
    }
}

fn main() -> ExitCode {
    let cli = match parse(std::env::args().skip(1).collect()) {
        Ok(Some(c)) => c,
        Ok(None) => {
            print!("{HELP}");
            return ExitCode::SUCCESS;
        }
        Err(e) => {
            eprintln!("erro: {e}\n\n{HELP}");
            return ExitCode::from(2);
        }
    };
    match execute(cli) {
        Ok(code) => ExitCode::from(code.clamp(0, 255) as u8),
        Err(e) => {
            error!("{e}");
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn p(a: &[&str]) -> Result<Option<Cli>> {
        parse(a.iter().map(|s| s.to_string()).collect())
    }

    #[test]
    fn parses_new_options() {
        let c = p(&["run", "--renderer", "HW", "--internal-scale", "4", "--crt", "forte", "--vfs-cache-mb", "0", "--widescreen"]).unwrap().unwrap();
        assert_eq!(c.run.renderer.as_deref(), Some("hw"));
        assert_eq!(c.run.internal_scale, Some(4));
        assert_eq!(c.run.crt, Some(options::Crt::Forte));
        assert_eq!(c.run.vfs_cache_mb, Some(0));
        assert!(c.run.widescreen);
    }

    #[test]
    fn crt_value_is_optional() {
        let c = p(&["--crt", "run"]).unwrap().unwrap();
        assert_eq!((c.run.crt, c.command.as_str()), (Some(options::Crt::Medio), "run"));
        assert!(p(&["run", "--crt"]).unwrap().unwrap().run.crt == Some(options::Crt::Medio));
    }

    #[test]
    fn rejects_bad_values() {
        assert!(p(&["run", "--renderer", "vulkan"]).is_err());
        assert!(p(&["run", "--internal-scale", "0"]).is_err());
        assert!(p(&["run", "--internal-scale", "9"]).is_err());
        assert!(p(&["run", "--vfs-cache-mb", "x"]).is_err());
        assert!(p(&["run", "--bands", "99"]).is_err());
        assert!(p(&["run", "--queue-kb", "1"]).is_err());
        assert!(p(&["run", "--crt-strength", "101"]).is_err());
    }

    #[test]
    fn parses_advanced_and_aliases() {
        let c = p(&["run", "--renderer", "hw-thread", "--bands", "auto", "--queue-kb", "8192", "--crt-strength", "60", "--fps-limit", "0"]).unwrap().unwrap();
        assert_eq!(c.run.renderer.as_deref(), Some("hw"));
        assert_eq!(c.run.bands, Some(options::Bands::Auto));
        assert_eq!((c.run.queue_kb, c.run.crt_strength, c.run.fps), (Some(8192), Some(60), Some(0)));
        assert_eq!(p(&["run", "--renderer", "cpu-serial"]).unwrap().unwrap().run.renderer.as_deref(), Some("cpu"));
    }

    #[test]
    fn parses_hw_cpuframe_threads_workers() {
        let c = p(&["run", "--hw-cpuframe", "--threads", "VU", "--hw-workers", "0"]).unwrap().unwrap();
        assert!(c.run.hw_cpuframe);
        assert_eq!((c.run.threads, c.run.hw_workers), (Some(options::Threads::Vu), Some(0)));
        assert!(p(&["run", "--threads", "all"]).is_err() && p(&["run", "--hw-workers", "99"]).is_err());
    }
}
