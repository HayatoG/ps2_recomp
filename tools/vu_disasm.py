"""Desmontador de microcodigo do VU0/VU1 (PS2), generico.

Uso:
  python -I tools/vu_disasm.py <blob.bin> [--start 0x0] [--end 0x1000]
  python -I tools/vu_disasm.py <gravacao.bin> --rec --unit 0 [--call N] [--start ...] [--end ...]

- Sem --rec, o arquivo e' a memoria de microcodigo crua (pares de 64 bits: palavra lower, palavra upper).
- Com --rec, o arquivo e' uma gravacao do PS2X_VU1_RECORD do runtime (formato em ps2_vu1_core.cpp,
  VuCallRecorder): usa o codigo da unidade pedida que vale na chamada N daquela unidade (padrao 0).
- Saida: endereco, palavras e mnemonicos do par (upper | lower), bits I/E/M/D/T. So le os bytes; nada e'
  executado. Logs em ./logs/vu_disasm.log (execute a partir do diretorio do jogo).
"""
from __future__ import annotations

import argparse
import logging
import struct
import sys
from pathlib import Path

log = logging.getLogger("vu_disasm")

DEST = ("", "w", "z", "zw", "y", "yw", "yz", "yzw", "x", "xw", "xz", "xzw", "xy", "xyw", "xyz", "xyzw")
BC = "xyzw"


def bits(word: int, hi: int, lo: int) -> int:
    return (word >> lo) & ((1 << (hi - lo + 1)) - 1)


def sext(value: int, width: int) -> int:
    return value - (1 << width) if value & (1 << (width - 1)) else value


def upper(word: int) -> str:
    d = DEST[bits(word, 24, 21)]
    ft, fs, fd = bits(word, 20, 16), bits(word, 15, 11), bits(word, 10, 6)
    op = word & 0x3F
    if (op & 0x3C) == 0x3C:
        code = (word & 3) | ((word >> 4) & 0x7C)
        bc = BC[code & 3]
        acc_bc = {0x00: "ADDA", 0x04: "SUBA", 0x08: "MADDA", 0x0C: "MSUBA", 0x18: "MULA"}
        if (code & ~3) in acc_bc:
            return f"{acc_bc[code & ~3]}{bc}.{d} ACC, vf{fs}, vf{ft}{bc}"
        if 0x10 <= code <= 0x13:
            return f"ITOF{(0, 4, 12, 15)[code & 3]}.{d} vf{ft}, vf{fs}"
        if 0x14 <= code <= 0x17:
            return f"FTOI{(0, 4, 12, 15)[code & 3]}.{d} vf{ft}, vf{fs}"
        simple = {0x1C: ("MULAq", "q"), 0x1E: ("MULAi", "i"), 0x20: ("ADDAq", "q"), 0x21: ("MADDAq", "q"),
                  0x22: ("ADDAi", "i"), 0x23: ("MADDAi", "i"), 0x24: ("SUBAq", "q"), 0x25: ("MSUBAq", "q"),
                  0x26: ("SUBAi", "i"), 0x27: ("MSUBAi", "i")}
        if code in simple:
            name, r = simple[code]
            return f"{name}.{d} ACC, vf{fs}, {r}"
        vec = {0x28: "ADDA", 0x29: "MADDA", 0x2A: "MULA", 0x2C: "SUBA", 0x2D: "MSUBA"}
        if code in vec:
            return f"{vec[code]}.{d} ACC, vf{fs}, vf{ft}"
        if code == 0x1D:
            return f"ABS.{d} vf{ft}, vf{fs}"
        if code == 0x1F:
            return f"CLIPw.xyz vf{fs}, vf{ft}w"
        if code == 0x2E:
            return f"OPMULA.xyz ACC, vf{fs}, vf{ft}"
        if code in (0x2F, 0x30):
            return "NOP"
        return f"?upper.special {code:#x}"
    bc = BC[op & 3]
    bcops = {0x00: "ADD", 0x04: "SUB", 0x08: "MADD", 0x0C: "MSUB", 0x10: "MAX", 0x14: "MINI", 0x18: "MUL"}
    if op < 0x1C and (op & ~3) in bcops:
        return f"{bcops[op & ~3]}{bc}.{d} vf{fd}, vf{fs}, vf{ft}{bc}"
    qi = {0x1C: ("MULq", "q"), 0x1D: ("MAXi", "i"), 0x1E: ("MULi", "i"), 0x1F: ("MINIi", "i"),
          0x20: ("ADDq", "q"), 0x21: ("MADDq", "q"), 0x22: ("ADDi", "i"), 0x23: ("MADDi", "i"),
          0x24: ("SUBq", "q"), 0x25: ("MSUBq", "q"), 0x26: ("SUBi", "i"), 0x27: ("MSUBi", "i")}
    if op in qi:
        name, r = qi[op]
        return f"{name}.{d} vf{fd}, vf{fs}, {r}"
    vec = {0x28: "ADD", 0x29: "MADD", 0x2A: "MUL", 0x2B: "MAX", 0x2C: "SUB", 0x2D: "MSUB", 0x2F: "MINI"}
    if op in vec:
        return f"{vec[op]}.{d} vf{fd}, vf{fs}, vf{ft}"
    if op == 0x2E:
        return f"OPMSUB.xyz vf{fd}, vf{fs}, vf{ft}"
    return f"?upper {op:#x}"


def lower(word: int) -> str:
    if word in (0, 0x8000033C):
        return "NOP"
    d = DEST[bits(word, 24, 21)]
    t, s, dd = bits(word, 20, 16), bits(word, 15, 11), bits(word, 10, 6)
    imm11 = sext(word & 0x7FF, 11)
    hi = bits(word, 31, 25)
    mem = {0x00: f"LQ.{d} vf{t}, {imm11}(vi{s})", 0x01: f"SQ.{d} vf{s}, {imm11}(vi{t})",
           0x04: f"ILW.{d} vi{t}, {imm11}(vi{s})", 0x05: f"ISW.{d} vi{t}, {imm11}(vi{s})"}
    if hi in mem:
        return mem[hi]
    if hi in (0x08, 0x09):
        imm15 = (word & 0x7FF) | ((word >> 10) & 0x7800)
        return f"{'IADDIU' if hi == 0x08 else 'ISUBIU'} vi{t}, vi{s}, {imm15:#x}"
    imm24 = word & 0xFFFFFF
    flag = {0x10: f"FCEQ vi1, {imm24:#x}", 0x11: f"FCSET {imm24:#x}", 0x12: f"FCAND vi1, {imm24:#x}",
            0x13: f"FCOR vi1, {imm24:#x}", 0x14: f"FSEQ vi{t}, {(bits(word, 21, 21) << 11) | (word & 0x7FF):#x}",
            0x15: f"FSSET {(bits(word, 21, 21) << 11) | (word & 0x7FF):#x}",
            0x16: f"FSAND vi{t}, {(bits(word, 21, 21) << 11) | (word & 0x7FF):#x}",
            0x17: f"FSOR vi{t}, {(bits(word, 21, 21) << 11) | (word & 0x7FF):#x}",
            0x18: f"FMEQ vi{t}, vi{s}", 0x1A: f"FMAND vi{t}, vi{s}", 0x1B: f"FMOR vi{t}, vi{s}",
            0x1C: f"FCGET vi{t}"}
    if hi in flag:
        return flag[hi]
    br = {0x20: f"B {imm11:+d}", 0x21: f"BAL vi{t}, {imm11:+d}", 0x24: f"JR vi{s}", 0x25: f"JALR vi{t}, vi{s}",
          0x28: f"IBEQ vi{t}, vi{s}, {imm11:+d}", 0x29: f"IBNE vi{t}, vi{s}, {imm11:+d}",
          0x2C: f"IBLTZ vi{s}, {imm11:+d}", 0x2D: f"IBGTZ vi{s}, {imm11:+d}",
          0x2E: f"IBLEZ vi{s}, {imm11:+d}", 0x2F: f"IBGEZ vi{s}, {imm11:+d}"}
    if hi in br:
        return br[hi]
    if hi != 0x40:
        return f"?lower {hi:#x}"
    funct = word & 0x3F
    ints = {0x30: f"IADD vi{dd}, vi{s}, vi{t}", 0x31: f"ISUB vi{dd}, vi{s}, vi{t}",
            0x32: f"IADDI vi{t}, vi{s}, {sext(dd, 5)}", 0x34: f"IAND vi{dd}, vi{s}, vi{t}",
            0x35: f"IOR vi{dd}, vi{s}, vi{t}"}
    if funct in ints:
        return ints[funct]
    if funct < 0x3C:
        return f"?lower.funct {funct:#x}"
    code = (word & 3) | ((word >> 4) & 0x7C)
    fsf, ftf = BC[bits(word, 22, 21)], BC[bits(word, 24, 23)]
    sp = {0x30: f"MOVE.{d} vf{t}, vf{s}", 0x31: f"MR32.{d} vf{t}, vf{s}", 0x34: f"LQI.{d} vf{t}, (vi{s}++)",
          0x35: f"SQI.{d} vf{s}, (vi{t}++)", 0x36: f"LQD.{d} vf{t}, (--vi{s})", 0x37: f"SQD.{d} vf{s}, (--vi{t})",
          0x38: f"DIV Q, vf{s}{fsf}, vf{t}{ftf}", 0x39: f"SQRT Q, vf{t}{ftf}",
          0x3A: f"RSQRT Q, vf{s}{fsf}, vf{t}{ftf}", 0x3B: "WAITQ", 0x3C: f"MTIR vi{t}, vf{s}{fsf}",
          0x3D: f"MFIR.{d} vf{t}, vi{s}", 0x3E: f"ILWR.{d} vi{t}, (vi{s})", 0x3F: f"ISWR.{d} vi{t}, (vi{s})",
          0x40: f"RNEXT.{d} vf{t}, R", 0x41: f"RGET.{d} vf{t}, R", 0x42: f"RINIT R, vf{s}{fsf}",
          0x43: f"RXOR R, vf{s}{fsf}", 0x64: f"MFP.{d} vf{t}, P", 0x68: f"XTOP vi{t}", 0x69: f"XITOP vi{t}",
          0x6C: f"XGKICK vi{s}", 0x70: f"ESADD P, vf{s}", 0x71: f"ERSADD P, vf{s}", 0x72: f"ELENG P, vf{s}",
          0x73: f"ERLENG P, vf{s}", 0x74: f"EATANxy P, vf{s}", 0x75: f"EATANxz P, vf{s}", 0x76: f"ESUM P, vf{s}",
          0x78: f"ESQRT P, vf{s}{fsf}", 0x79: f"ERSQRT P, vf{s}{fsf}", 0x7A: f"ERCPR P, vf{s}{fsf}",
          0x7B: "WAITP", 0x7C: f"ESIN P, vf{s}{fsf}", 0x7D: f"EATAN P, vf{s}{fsf}", 0x7E: f"EEXP P, vf{s}{fsf}"}
    return sp.get(code, f"?lower.special {code:#x}")


def pair_text(lo: int, up: int) -> str:
    flags = "".join(ch for ch, bit in zip("IEMDT", (31, 30, 29, 28, 27)) if up & (1 << bit))
    up_text = upper(up & 0x07FFFFFF)
    if up & 0x80000000:
        imm = struct.unpack("<f", struct.pack("<I", lo))[0]
        lo_text = f"LOI {imm!r}"
    else:
        lo_text = lower(lo)
    return f"{up_text:<40} | {lo_text:<34} {flags}"


def code_from_record(path: Path, unit: int, call: int) -> bytes:
    """Codigo da unidade valido na chamada `call` (contada so entre as chamadas dessa unidade)."""
    data = path.read_bytes()
    pos = 0
    code = b""
    seen = 0
    while pos + 40 <= len(data):
        header = struct.unpack_from("<10I", data, pos)
        if header[0] != 0x31525556:
            raise ValueError(f"magic invalido no offset {pos}")
        rec_unit, has_code, code_size, data_size = header[1], header[3], header[8], header[9]
        pos += 40 + 8
        (state_size,) = struct.unpack_from("<I", data, pos)
        pos += 4 + state_size
        if has_code:
            if rec_unit == unit:
                code = data[pos:pos + code_size]
            pos += code_size
        pos += data_size
        if rec_unit == unit:
            if seen == call:
                return code
            seen += 1
    raise ValueError(f"so {seen} chamadas da unidade {unit} na gravacao")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("file", type=Path)
    ap.add_argument("--rec", action="store_true", help="o arquivo e' uma gravacao PS2X_VU1_RECORD")
    ap.add_argument("--unit", type=int, default=1, choices=(0, 1))
    ap.add_argument("--call", type=int, default=0)
    ap.add_argument("--start", type=lambda v: int(v, 0), default=0)
    ap.add_argument("--end", type=lambda v: int(v, 0), default=None)
    args = ap.parse_args()
    Path("logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler("logs/vu_disasm.log", encoding="utf-8")])
    code = code_from_record(args.file, args.unit, args.call) if args.rec else args.file.read_bytes()
    end = min(args.end if args.end is not None else len(code), len(code))
    log.info("%s unit=%d call=%d faixa=%#x-%#x (%d bytes de codigo)", args.file, args.unit, args.call,
             args.start, end, len(code))
    for pc in range(args.start & ~7, end - 7, 8):
        lo, up = struct.unpack_from("<II", code, pc)
        print(f"{pc:04x} [{pc // 8:03x}]  {up:08x} {lo:08x}  {pair_text(lo, up)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
