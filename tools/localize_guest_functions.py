"""Gera copias "localizadas" de funcoes geradas pelo PS2Recomp (registradores do guest em variaveis locais C++).

O gerador escreve cada registrador do guest em R5900Context (ctx->r[], ctx->vu0_vf[], ctx->pc a cada instrucao...).
Nas funcoes quentes o custo e' esse trafego de memoria, nao a conta. Esta ferramenta reescreve o C++ gerado de uma
funcao para que o estado do guest que ela usa viva em variaveis locais: carregado de ctx na entrada (e de novo
depois de cada chamada ao runtime), nunca relido de ctx no meio. Cada escrita de registrador vai na hora tambem
para ctx ("write-through", para o local morrer cedo e ficar num registrador do host); so pc, branch_pc e
in_delay_slot sao devolvidos apenas em cada saida e antes de chamar o runtime. As expressoes sao as do gerador,
sem mudanca; leituras/escritas de memoria, checkpoints e chamadas passam por um objeto "env" (ver
ps2xRuntime/include/ps2_native_localized.h), entao o mesmo corpo serve ao runtime real e ao modo de verificacao.
Resultado identico bit a bit por construcao (mesmos registradores, memoria, flags, checkpoints e saidas).

Se aparecer qualquer construcao que a ferramenta nao conhece (outro campo de ctx, chamada ao runtime nao prevista,
escrita em $zero...), ela PARA com erro em vez de gerar algo duvidoso.

Uso (a partir do diretorio do jogo):
  python -I ../tools/localize_guest_functions.py --runner work/ps2recomp_game/ps2xRuntime/src/runner \
      --spec recomp/localize.txt [--log logs/localize_guest_functions.log]

Arquivo --spec (texto; '#' comenta):
  output    <arquivo .inc gerado, relativo a --runner>
  namespace <namespace C++ do codigo gerado>
  function  <nome da funcao gerada, ex.: FUN_001bf940_0x1bf940>   (uma linha por funcao)

A saida e' derivada do codigo do jogo: fica na arvore gerada (src/runner, ignorada pelo git), nunca versionada.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

SIGNATURE = re.compile(r"^void (\w+)\(uint8_t\* rdram, R5900Context\* ctx, PS2Runtime \*runtime\) \{\s*$")
ADDRESS = re.compile(r"^// Address: 0x([0-9a-fA-F]+) - 0x([0-9a-fA-F]+)\s*$")

# Campos escalares de R5900Context que o codigo gerado le/escreve diretamente; tipo vem de decltype.
SCALAR_FIELDS = (
    "pc", "insn_count", "hi", "lo", "hi1", "lo1", "sa", "vu0_q", "vu0_p", "vu0_i", "vu0_r", "vu0_acc",
    "vu0_status", "vu0_mac_flags", "vu0_clip_flags", "vu0_clip_flags2", "in_delay_slot", "branch_pc",
    "f_acc", "fcr31",
)

GPR_READ = re.compile(r"\bGPR_(U32|S32|U64|S64|VEC)\(ctx, (\d+)\)")
GPR_WRITE = re.compile(r"\bSET_GPR_(U32|ZE32|S32|U64|S64|VEC)\(ctx, (\d+), ")
GPR_ZERO = {"U32": "0U", "S32": "0", "U64": "0ULL", "S64": "0LL", "VEC": "_mm_setzero_si128()"}
MEMORY = re.compile(r"\b(READ|WRITE)(8|16|32|64|128)\(")
DISPATCH_IF = re.compile(r"^(\s*)if \(!runtime->dispatchGuestBranch\(rdram, ctx, (.*)\)\) \{\s*$")
DISPATCH_VOID = re.compile(r"^(\s*)\(void\)runtime->dispatchGuestBranch\(rdram, ctx, (.*)\);\s*$")
SIGNAL = re.compile(r"runtime->SignalException\(ctx, (\w+)\);")
CHECKPOINT_LABEL = re.compile(r"ctx->pc = (0x[0-9A-Fa-f]+)u;\s*\n\s*if \(runtime->eeCheckpointDue\(")
CALL_TARGET = re.compile(
    r"runtime->dispatchGuestBranch\(rdram, ctx, ([^,]+), [^,]+, [^,]+, PS2Runtime::GuestBranchKind::(DirectCall|IndirectCall)")
LVALUE_OP = r"\s*(?:=(?!=)|\|=|&=|\^=|\+=|-=|\*=|/=|<<=|>>=)"

# Campos escritos so no fim (em toda saida e antes de chamar o runtime): mudam a cada instrucao e quase nunca
# sao lidos. Todo o resto e' "write-through": cada escrita vai na hora para ctx, e o local so vive enquanto o
# valor e' usado (sem isso o MSVC mantem tudo vivo ate a proxima saida e derrama tudo na pilha).
WRITE_BACK = ("pc", "branch_pc", "in_delay_slot")
WT_NAME = r"(n_vf\d+|n_f\d+|L_(?!(?:" + "|".join(WRITE_BACK) + r")\b)\w+)"
WT_ASSIGN = re.compile(r"(?<![\w>.])" + WT_NAME + r"(\s*(?:=(?!=)|\|=|&=|\^=|\+=|-=|\*=|/=|<<=|>>=)\s*[^;]*;)")
WT_MEMCPY = re.compile(r"std::memcpy\(&" + WT_NAME + r", ([^;]*)\);")
WT_MAC = re.compile(r"ps2n_update_mac\(L_vu0_mac_flags, ([^;]*)\);")


def sync_of(local: str) -> str:
    """Comando que escreve o local de volta no campo de ctx correspondente."""
    match = re.fullmatch(r"n_vf(\d+)", local)
    if match:
        return f"ctx->vu0_vf[{match.group(1)}] = {local};"
    match = re.fullmatch(r"n_f(\d+)", local)
    if match:
        return f"ctx->f[{match.group(1)}] = {local};"
    return f"ctx->{local[2:]} = {local};"


def write_through(line: str, where: str) -> str:
    out = WT_MAC.sub(lambda m: f"{{ ps2n_update_mac(L_vu0_mac_flags, {m.group(1)}); ctx->vu0_mac_flags = L_vu0_mac_flags; }}", line)
    out = WT_MEMCPY.sub(lambda m: f"{{ std::memcpy(&{m.group(1)}, {m.group(2)}); {sync_of(m.group(1))} }}", out)
    out = WT_ASSIGN.sub(lambda m: f"{{ {m.group(1)}{m.group(2)} {sync_of(m.group(1))} }}", out)
    # Toda escrita num local write-through precisa ter virado uma das formas acima.
    probe = WT_ASSIGN.sub("", WT_MEMCPY.sub("", WT_MAC.sub("", line)))
    probe = re.sub(r"(std::memcpy\(&\w+, )&" + WT_NAME + r"\b", r"\1", probe)  # local como ORIGEM de memcpy: leitura
    if re.search(r"(?<![\w>.])" + WT_NAME + LVALUE_OP, probe) or re.search(r"&" + WT_NAME + r"\b", probe):
        raise LocalizeError(f"{where}: escrita em registrador numa forma nao prevista: {line.strip()}")
    return out


class LocalizeError(Exception):
    pass


@dataclass
class Function:
    name: str
    start: int
    end: int
    source_hash: str
    body: list[str]
    preempt: list[int] = field(default_factory=list)
    gprs: set[int] = field(default_factory=set)
    gprs_written: set[int] = field(default_factory=set)
    vfs: set[int] = field(default_factory=set)
    vfs_written: set[int] = field(default_factory=set)
    fprs: set[int] = field(default_factory=set)
    fprs_written: set[int] = field(default_factory=set)
    scalars: set[str] = field(default_factory=set)
    scalars_written: set[str] = field(default_factory=set)
    uses_dispatch: bool = False


class Log:
    def __init__(self, path: Path | None):
        self.path = path
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def __call__(self, level: str, message: str) -> None:
        line = f"{dt.datetime.now().isoformat(timespec='seconds')} [{level}] {message}"
        print(line)
        if self.path:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")


def read_spec(path: Path) -> tuple[str, str, list[str]]:
    output, namespace, functions = None, None, []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        key, _, value = line.partition(" ")
        value = value.strip()
        if key == "output":
            output = value
        elif key == "namespace":
            namespace = value
        elif key == "function":
            functions.append(value)
        else:
            raise LocalizeError(f"{path}: chave desconhecida '{key}'")
    if not output or not namespace or not functions:
        raise LocalizeError(f"{path}: precisa de output, namespace e ao menos uma function")
    if not re.fullmatch(r"[A-Za-z_]\w*", namespace):
        raise LocalizeError(f"{path}: namespace invalido '{namespace}'")
    return output, namespace, functions


def extract(source: Path, name: str) -> Function:
    raw = source.read_bytes()
    lines = raw.decode("utf-8").splitlines()
    start = end = None
    body_start = None
    for index, line in enumerate(lines):
        match = ADDRESS.match(line)
        if match:
            start, end = int(match.group(1), 16), int(match.group(2), 16)
        match = SIGNATURE.match(line)
        if match:
            if match.group(1) != name:
                raise LocalizeError(f"{source}: funcao {match.group(1)}, esperava {name}")
            body_start = index + 1
            break
    if body_start is None or start is None:
        raise LocalizeError(f"{source}: assinatura ou linha '// Address:' nao encontrada")
    closing = max(i for i, line in enumerate(lines) if line.rstrip() == "}")
    if closing <= body_start or any(l.strip() for l in lines[closing + 1:]):
        raise LocalizeError(f"{source}: corpo da funcao nao termina no ultimo '}}' do arquivo")
    body = [l for l in lines[body_start:closing] if not l.strip().startswith("//")]
    return Function(name, start, end, hashlib.sha256(raw).hexdigest(), body)


def replace_gprs(text: str, fn: Function, where: str) -> str:
    def read(match: re.Match) -> str:
        kind, reg = match.group(1), int(match.group(2))
        if reg == 0:
            return GPR_ZERO[kind]
        fn.gprs.add(reg)
        return f"NGPR_{kind}({reg})"

    def write(match: re.Match) -> str:
        kind, reg = match.group(1), int(match.group(2))
        if reg == 0:
            raise LocalizeError(f"{where}: escrita em $zero (o gerador nao avaliaria o valor): {text.strip()}")
        fn.gprs.add(reg)
        fn.gprs_written.add(reg)
        return f"NSET_GPR_{kind}({reg}, "

    return GPR_READ.sub(read, GPR_WRITE.sub(write, text))


def replace_fields(text: str, fn: Function) -> str:
    def vf(match: re.Match) -> str:
        fn.vfs.add(int(match.group(1)))
        return f"n_vf{match.group(1)}"

    def fpr(match: re.Match) -> str:
        fn.fprs.add(int(match.group(1)))
        return f"n_f{match.group(1)}"

    def scalar(match: re.Match) -> str:
        fn.scalars.add(match.group(1))
        return f"L_{match.group(1)}"

    text = re.sub(r"ctx->vu0_vf\[(\d+)\]", vf, text)
    text = re.sub(r"ctx->f\[(\d+)\]", fpr, text)
    text = re.sub(r"ctx->(" + "|".join(SCALAR_FIELDS) + r")\b", scalar, text)
    if "ps2_vu0_update_mac(ctx, " in text:
        fn.scalars.add("vu0_mac_flags")
        text = text.replace("ps2_vu0_update_mac(ctx, ", "ps2n_update_mac(L_vu0_mac_flags, ")
    return text


def transform_line(line: str, fn: Function, where: str) -> str:
    if line.lstrip().startswith("#"):
        return line  # diretivas do preprocessador ficam como estao
    match = DISPATCH_IF.match(line)
    if match:
        fn.uses_dispatch = True
        indent, args = match.groups()
        line = (f"{indent}PS2N_FLUSH(); ps2n_ok = env.dispatch(ctx, {args}); PS2N_RELOAD();\n"
                f"{indent}if (!ps2n_ok) {{")
    match = DISPATCH_VOID.match(line)
    if match:
        indent, args = match.groups()
        line = f"{indent}PS2N_FLUSH(); (void)env.dispatch(ctx, {args}); PS2N_RELOAD();"
    line = SIGNAL.sub(r"{ PS2N_FLUSH(); env.signalException(ctx, \1); PS2N_RELOAD(); }", line)
    line = line.replace("runtime->eeCheckpointDue(", "env.checkpoint(")
    line = MEMORY.sub(lambda m: f"env.{m.group(1).lower()}{m.group(2)}(", line)
    line = replace_gprs(line, fn, where)
    line = replace_fields(line, fn)

    # Nada do contexto/runtime pode sobrar fora das formas conhecidas.
    probe = line.replace("env.dispatch(ctx, ", "").replace("env.signalException(ctx, ", "")
    for token, what in ((r"\bctx\b", "uso de ctx"), (r"\bruntime\b", "chamada ao runtime"), (r"\brdram\b", "acesso direto a rdram"),
                        (r"\bFAST_(READ|WRITE)", "acesso FAST_*"), (r"\b(SET_)?GPR_\w+\(ctx", "macro de GPR")):
        if re.search(token, probe):
            raise LocalizeError(f"{where}: {what} nao suportado: {line.strip()}")

    line = write_through(line, where)
    return re.sub(r"\breturn;", "{ PS2N_FLUSH(); return; }", line)


def collect_writes(fn: Function, text: str) -> None:
    for reg in fn.vfs:
        if re.search(rf"\bn_vf{reg}{LVALUE_OP}", text) or re.search(rf"&n_vf{reg}\b", text):
            fn.vfs_written.add(reg)
    for reg in fn.fprs:
        if re.search(rf"\bn_f{reg}{LVALUE_OP}", text) or re.search(rf"&n_f{reg}\b", text):
            fn.fprs_written.add(reg)
    for name in fn.scalars:
        if re.search(rf"\bL_{name}{LVALUE_OP}", text) or re.search(rf"&L_{name}\b", text) \
                or f"ps2n_update_mac(L_{name}, " in text:
            fn.scalars_written.add(name)


def localize(fn: Function, source: Path) -> str:
    joined = "\n".join(fn.body)
    labels = {int(x, 16) for x in CHECKPOINT_LABEL.findall(joined)}
    for target, _kind in CALL_TARGET.findall(joined):
        if not re.fullmatch(r"0x[0-9A-Fa-f]+u", target.strip()):
            raise LocalizeError(f"{source}: chamada com alvo variavel ({target}); a verificacao nao saberia a preempcao")
        labels.add(int(target.strip()[:-1], 16))
    fn.preempt = sorted(labels)

    out = [transform_line(line, fn, f"{source.name}:{n}") for n, line in enumerate(fn.body, 1)]
    text = "\n".join(out)
    collect_writes(fn, text)

    gprs, vfs, fprs, scalars = sorted(fn.gprs), sorted(fn.vfs), sorted(fn.fprs), sorted(fn.scalars)
    decl = []
    decl += [f"    uint64_t n_r{r}_lo, n_r{r}_hi;" for r in gprs]
    decl += [f"    NGPR_LOAD({r});" for r in gprs]
    decl += [f"    __m128 n_vf{r} = ctx->vu0_vf[{r}];" for r in vfs]
    decl += [f"    float n_f{r} = ctx->f[{r}];" for r in fprs]
    decl += [f"    decltype(R5900Context::{s}) L_{s} = ctx->{s};" for s in scalars]
    if fn.uses_dispatch:
        decl.append("    bool ps2n_ok = false;")

    # Registradores ja foram escritos em ctx na hora (write-through); so os campos write-back sobram.
    flush = [f"ctx->{s} = L_{s};" for s in sorted(fn.scalars_written) if s in WRITE_BACK]
    reload = [f"NGPR_LOAD({r});" for r in gprs]
    reload += [f"n_vf{r} = ctx->vu0_vf[{r}];" for r in vfs]
    reload += [f"n_f{r} = ctx->f[{r}];" for r in fprs]
    reload += [f"L_{s} = ctx->{s};" for s in scalars]

    def macro(name: str, items: list[str]) -> str:
        if not items:
            return f"#define {name}() do {{ }} while (0)"
        return f"#define {name}() do {{ " + " ".join(items) + " } while (0)"

    preempt = ", ".join(f"0x{x:x}u" for x in fn.preempt) or "0u"
    return "\n".join([
        f"// {fn.name}: 0x{fn.start:x} - 0x{fn.end:x}, de {source.name} (sha256 {fn.source_hash})",
        f"// GPR {gprs}, VF {vfs}, FPR {fprs}, escalares {scalars}",
        macro("PS2N_FLUSH", flush),
        macro("PS2N_RELOAD", reload),
        "template <class Env>",
        f"void {fn.name}(R5900Context *ctx, Env &env)",
        "{",
        *decl,
        text,
        "    PS2N_FLUSH();",
        "}",
        "#undef PS2N_FLUSH",
        "#undef PS2N_RELOAD",
        f"inline void live_{fn.name}(uint8_t *rdram, R5900Context *ctx, PS2Runtime *runtime)",
        "{",
        "    Ps2NativeLiveEnv env{rdram, ctx, runtime};",
        f"    {fn.name}(ctx, env);",
        "}",
        f"inline void shadow_{fn.name}(R5900Context *ctx, Ps2NativeShadowEnv &env)",
        "{",
        f"    {fn.name}(ctx, env);",
        "}",
        f"inline constexpr uint32_t kPreempt_{fn.name}[] = {{{preempt}}};",
        "",
    ])


def render(namespace: str, functions: list[Function], parts: list[str]) -> str:
    table = []
    for fn in functions:
        count = len(fn.preempt)
        table.append(f'    {{"{fn.name}", 0x{fn.start:x}u, 0x{fn.end:x}u, &live_{fn.name}, &shadow_{fn.name}, '
                     f'kPreempt_{fn.name}, {count}u, "{fn.source_hash}"}},')
    return "\n".join([
        "// GERADO por tools/localize_guest_functions.py - NAO EDITAR, NAO VERSIONAR (derivado do codigo do jogo).",
        "// Copias localizadas (registradores do guest em locais) de funcoes geradas; semantica identica.",
        "#pragma once",
        '#include "ps2_native_localized.h"',
        "#ifdef PS2_FUNCTION_LOG_TRACKER",
        '#include "ps2_log.h"',
        "#endif",
        "",
        f"namespace {namespace}",
        "{",
        *parts,
        "inline constexpr Ps2LocalizedFunctionInfo kFunctions[] = {",
        *table,
        "};",
        f"}} // namespace {namespace}",
        "",
    ])


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runner", type=Path, required=True, help="pasta com o C++ gerado (src/runner)")
    parser.add_argument("--spec", type=Path, required=True, help="arquivo com output/namespace/function")
    parser.add_argument("--log", type=Path, default=Path("logs/localize_guest_functions.log"))
    args = parser.parse_args(argv)
    log = Log(args.log)
    try:
        output, namespace, names = read_spec(args.spec)
        functions, parts = [], []
        for name in names:
            source = args.runner / f"{name}.cpp"
            if not source.is_file():
                raise LocalizeError(f"nao encontrado: {source}")
            fn = extract(source, name)
            parts.append(localize(fn, source))
            functions.append(fn)
            log("INFO", f"{name}: 0x{fn.start:x}-0x{fn.end:x}, {len(fn.body)} linhas, GPR {len(fn.gprs)} "
                        f"(escritos {len(fn.gprs_written)}), VF {len(fn.vfs)} (escritos {len(fn.vfs_written)}), "
                        f"FPR {len(fn.fprs)}, escalares {sorted(fn.scalars)}, preempcao {[hex(x) for x in fn.preempt]}")
        target = args.runner / output
        text = render(namespace, functions, parts)
        if target.is_file() and target.read_text(encoding="utf-8") == text:
            log("INFO", f"{target}: sem mudanca")
        else:
            target.write_text(text, encoding="utf-8", newline="\n")
            log("INFO", f"{target}: gravado ({len(functions)} funcoes)")
    except (LocalizeError, OSError, UnicodeDecodeError) as error:
        log("ERROR", str(error))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
