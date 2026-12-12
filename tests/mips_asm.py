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


def r_type(funct: int, rd: int = 0, rs: int = 0, rt: int = 0, shamt: int = 0) -> int:
    return (rs & 31) << 21 | (rt & 31) << 16 | (rd & 31) << 11 | (shamt & 31) << 6 | funct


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
