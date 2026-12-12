from __future__ import annotations

R_FUNCT = {
    "sll": 0x00, "srl": 0x02, "sra": 0x03, "sllv": 0x04, "srlv": 0x06, "srav": 0x07,
    "jr": 0x08, "jalr": 0x09, "syscall": 0x0C, "break": 0x0D,
    "mfhi": 0x10, "mthi": 0x11, "mflo": 0x12, "mtlo": 0x13,
    "mult": 0x18, "multu": 0x19, "div": 0x1A, "divu": 0x1B,
    "add": 0x20, "addu": 0x21, "sub": 0x22, "subu": 0x23,
    "and": 0x24, "or": 0x25, "xor": 0x26, "nor": 0x27, "slt": 0x2A, "sltu": 0x2B,
}

REGIMM_RT = {"bltz": 0x00, "bgez": 0x01, "bltzal": 0x10, "bgezal": 0x11}

I_OPCODE = {
    "beq": 0x04, "bne": 0x05, "blez": 0x06, "bgtz": 0x07,
    "addi": 0x08, "addiu": 0x09, "slti": 0x0A, "sltiu": 0x0B,
    "andi": 0x0C, "ori": 0x0D, "xori": 0x0E, "lui": 0x0F,
    "lb": 0x20, "lh": 0x21, "lwl": 0x22, "lw": 0x23, "lbu": 0x24, "lhu": 0x25, "lwr": 0x26,
    "sb": 0x28, "sh": 0x29, "swl": 0x2A, "sw": 0x2B, "swr": 0x2E,
}

J_OPCODE = {"j": 0x02, "jal": 0x03}


def r_type(funct: int, rd: int = 0, rs: int = 0, rt: int = 0, shift_amount: int = 0) -> int:
    return (rs & 31) << 21 | (rt & 31) << 16 | (rd & 31) << 11 | (shift_amount & 31) << 6 | funct


def i_type(op: int, rs: int, rt: int, imm: int) -> int:
    return op << 26 | (rs & 31) << 21 | (rt & 31) << 16 | (imm & 0xFFFF)


def j_type(op: int, target: int) -> int:
    return op << 26 | (target & 0x03FF_FFFF)


def regimm(name: str, rs: int, offset: int) -> int:
    return i_type(0x01, rs, REGIMM_RT[name], offset)


def mfc0(rt: int, rd: int) -> int:
    return 0x10 << 26 | 0x00 << 21 | (rt & 31) << 16 | (rd & 31) << 11


def mtc0(rt: int, rd: int) -> int:
    return 0x10 << 26 | 0x04 << 21 | (rt & 31) << 16 | (rd & 31) << 11


def rfe() -> int:
    return 0x10 << 26 | 1 << 25 | 0x10


REG_NAMES = [
    "zero", "at", "v0", "v1", "a0", "a1", "a2", "a3",
    "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7",
    "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7",
    "t8", "t9", "k0", "k1", "gp", "sp", "fp", "ra",
]

R3 = {"add", "addu", "sub", "subu", "and", "or", "xor", "nor", "slt", "sltu"}
SHIFT_IMM = {"sll", "srl", "sra"}
SHIFT_VAR = {"sllv", "srlv", "srav"}
I_ARITH = {"addi", "addiu", "slti", "sltiu", "andi", "ori", "xori"}
MEMORY = {"lb", "lh", "lwl", "lw", "lbu", "lhu", "lwr", "sb", "sh", "swl", "sw", "swr"}
BRANCH2 = {"beq", "bne"}
BRANCH1 = {"blez", "bgtz"}


def reg(token: str) -> int:
    name = token.strip().removeprefix("$")
    index = int(name) if name.isdigit() else REG_NAMES.index(name)
    if not 0 <= index < 32:
        raise ValueError(f"bad register {token!r}")
    return index


def number(token: str) -> int:
    return int(token.strip(), 0)


def split_memory_operand(token: str) -> tuple[int, int]:
    offset, base = token.strip().rstrip(")").split("(")
    return number(offset) if offset.strip() else 0, reg(base)


def expand(mnemonic: str, operands: list[str]) -> list[tuple[str, list[str]]]:
    if mnemonic == "nop":
        return [("sll", ["$0", "$0", "0"])]
    if mnemonic == "li":
        value = number(operands[1]) & 0xFFFF_FFFF
        return [("lui", [operands[0], str(value >> 16)]), ("ori", [operands[0], operands[0], str(value & 0xFFFF)])]
    if mnemonic == "la":
        return [("la.hi", operands), ("la.lo", operands)]
    if mnemonic == "move":
        return [("addu", [operands[0], operands[1], "$0"])]
    if mnemonic == "b":
        return [("beq", ["$0", "$0", operands[0]])]
    return [(mnemonic, operands)]


def encode(mnemonic: str, ops: list[str], pc: int, labels: dict[str, int]) -> int:
    def offset_to(label: str) -> int:
        return ((labels[label.strip()] - (pc + 4)) >> 2) & 0xFFFF

    if mnemonic == "la.hi":
        return i_type(I_OPCODE["lui"], 0, reg(ops[0]), labels[ops[1]] >> 16)
    if mnemonic == "la.lo":
        return i_type(I_OPCODE["ori"], reg(ops[0]), reg(ops[0]), labels[ops[1]])
    if mnemonic == ".word":
        return number(ops[0]) & 0xFFFF_FFFF
    if mnemonic in R3:
        return r_type(R_FUNCT[mnemonic], reg(ops[0]), reg(ops[1]), reg(ops[2]))
    if mnemonic in SHIFT_IMM:
        return r_type(R_FUNCT[mnemonic], reg(ops[0]), 0, reg(ops[1]), number(ops[2]))
    if mnemonic in SHIFT_VAR:
        return r_type(R_FUNCT[mnemonic], reg(ops[0]), reg(ops[2]), reg(ops[1]))
    if mnemonic == "jr":
        return r_type(R_FUNCT["jr"], 0, reg(ops[0]))
    if mnemonic == "jalr":
        rd, rs = (31, reg(ops[0])) if len(ops) == 1 else (reg(ops[0]), reg(ops[1]))
        return r_type(R_FUNCT["jalr"], rd, rs)
    if mnemonic in ("mfhi", "mflo"):
        return r_type(R_FUNCT[mnemonic], reg(ops[0]))
    if mnemonic in ("mthi", "mtlo"):
        return r_type(R_FUNCT[mnemonic], 0, reg(ops[0]))
    if mnemonic in ("mult", "multu", "div", "divu"):
        return r_type(R_FUNCT[mnemonic], 0, reg(ops[0]), reg(ops[1]))
    if mnemonic in ("syscall", "break"):
        return r_type(R_FUNCT[mnemonic]) | (number(ops[0]) << 6 if ops else 0)
    if mnemonic in I_ARITH:
        return i_type(I_OPCODE[mnemonic], reg(ops[1]), reg(ops[0]), number(ops[2]))
    if mnemonic == "lui":
        return i_type(I_OPCODE["lui"], 0, reg(ops[0]), number(ops[1]))
    if mnemonic in MEMORY:
        offset, base = split_memory_operand(ops[1])
        return i_type(I_OPCODE[mnemonic], base, reg(ops[0]), offset)
    if mnemonic in BRANCH2:
        return i_type(I_OPCODE[mnemonic], reg(ops[0]), reg(ops[1]), offset_to(ops[2]))
    if mnemonic in BRANCH1:
        return i_type(I_OPCODE[mnemonic], reg(ops[0]), 0, offset_to(ops[1]))
    if mnemonic in REGIMM_RT:
        return regimm(mnemonic, reg(ops[0]), offset_to(ops[1]))
    if mnemonic in J_OPCODE:
        return j_type(J_OPCODE[mnemonic], labels[ops[0].strip()] >> 2)
    if mnemonic == "mfc0":
        return mfc0(reg(ops[0]), reg(ops[1]))
    if mnemonic == "mtc0":
        return mtc0(reg(ops[0]), reg(ops[1]))
    if mnemonic == "rfe":
        return rfe()
    raise ValueError(f"unknown mnemonic {mnemonic!r}")


def assemble(source: str, base: int) -> list[int]:
    labels: dict[str, int] = {}
    instructions: list[tuple[int, str, list[str]]] = []
    pc = base
    for raw in source.splitlines():
        line = raw.split("#", 1)[0].strip()
        while ":" in line:
            label, line = line.split(":", 1)
            labels[label.strip()] = pc
            line = line.strip()
        if not line:
            continue
        mnemonic, _, rest = line.partition(" ")
        operands = [op.strip() for op in rest.split(",")] if rest.strip() else []
        for expanded in expand(mnemonic.lower(), operands):
            instructions.append((pc, *expanded))
            pc += 4
    return [encode(m, ops, at, labels) for at, m, ops in instructions]
