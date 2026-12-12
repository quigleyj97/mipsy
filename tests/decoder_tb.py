from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

import cocotb
import mips_asm as asm
from cocotb.triggers import Timer
from pkg_consts import read_constants

if TYPE_CHECKING:
    from stubs.mips_decoder import MipsDecoder as DUT
else:
    DUT = Any

ALU = read_constants("ALU", "alu_op_t")
RES = read_constants("RES", "result_src_t")
MEM = read_constants("MEM", "mem_op_t")
BR = read_constants("BR", "branch_op_t")
JMP = read_constants("JMP", "jump_op_t")
MD = read_constants("MD", "md_op_t")
EXC = read_constants("EXC", "exc_op_t")
COP0 = read_constants("COP0", "cop0_op_t")


@dataclass
class Decoded:
    alu_control: int = ALU["ADD"]
    operand_b_is_immediate: int = 0
    shift_amount_from_rs: int = 0
    immediate: int = 0
    write_register: int = 0
    reads_rs: int = 0
    reads_rt: int = 0
    result_source: int = RES["ALU"]
    memory_operation: int = MEM["NONE"]
    branch_condition: int = BR["NONE"]
    jump_kind: int = JMP["NONE"]
    muldiv_operation: int = MD["NONE"]
    trap_on_overflow: int = 0
    exception_kind: int = EXC["NONE"]
    cop0_operation: int = COP0["NONE"]


R_ALU = {
    "add": ("ADD", 1), "addu": ("ADD", 0), "sub": ("SUB", 1), "subu": ("SUB", 0),
    "and": ("AND", 0), "or": ("OR", 0), "xor": ("XOR", 0), "nor": ("NOR", 0),
    "slt": ("SLT", 0), "sltu": ("SLTU", 0),
}
SHIFTS = {
    "sll": ("SLL", 0), "srl": ("SRL", 0), "sra": ("SRA", 0),
    "sllv": ("SLL", 1), "srlv": ("SRL", 1), "srav": ("SRA", 1),
}
MULDIV = {"mult": "MULT", "multu": "MULTU", "div": "DIV", "divu": "DIVU"}
I_ALU = {
    "addi": ("ADD", True, 1), "addiu": ("ADD", True, 0), "slti": ("SLT", True, 0),
    "sltiu": ("SLTU", True, 0), "andi": ("AND", False, 0), "ori": ("OR", False, 0),
    "xori": ("XOR", False, 0),
}
LOADS = {"lb": "LB", "lh": "LH", "lwl": "LWL", "lw": "LW", "lbu": "LBU", "lhu": "LHU", "lwr": "LWR"}
STORES = {"sb": "SB", "sh": "SH", "swl": "SWL", "sw": "SW", "swr": "SWR"}
BRANCHES = {"beq": "EQ", "bne": "NE", "blez": "LEZ", "bgtz": "GTZ"}
REGIMM = {0x00: ("LTZ", False), 0x01: ("GEZ", False), 0x10: ("LTZ", True), 0x11: ("GEZ", True)}

FUNCT_NAME = {v: k for k, v in asm.R_FUNCT.items()}
OPCODE_NAME = {v: k for k, v in asm.I_OPCODE.items()} | {v: k for k, v in asm.J_OPCODE.items()}


def sext16(x: int) -> int:
    return (x - 0x1_0000 if x & 0x8000 else x) & 0xFFFF_FFFF


def model(word: int) -> Decoded:
    op = word >> 26
    rs = (word >> 21) & 31
    rt = (word >> 16) & 31
    rd = (word >> 11) & 31
    funct = word & 63
    imm16 = word & 0xFFFF
    d = Decoded(immediate=sext16(imm16))

    if op == 0:
        name = FUNCT_NAME.get(funct)
        if name in R_ALU:
            alu, ovf = R_ALU[name]
            d.alu_control, d.trap_on_overflow, d.write_register, d.reads_rs, d.reads_rt = ALU[alu], ovf, rd, 1, 1
        elif name in SHIFTS:
            alu, var = SHIFTS[name]
            d.alu_control, d.shift_amount_from_rs, d.write_register, d.reads_rs, d.reads_rt = ALU[alu], var, rd, var, 1
        elif name in MULDIV:
            d.muldiv_operation, d.reads_rs, d.reads_rt = MD[MULDIV[name]], 1, 1
        elif name == "jr":
            d.jump_kind, d.reads_rs = JMP["REG"], 1
        elif name == "jalr":
            d.jump_kind, d.reads_rs, d.write_register, d.result_source = JMP["REG"], 1, rd, RES["LINK"]
        elif name == "syscall":
            d.exception_kind = EXC["SYSCALL"]
        elif name == "break":
            d.exception_kind = EXC["BREAK"]
        elif name == "mfhi":
            d.write_register, d.result_source = rd, RES["HI"]
        elif name == "mflo":
            d.write_register, d.result_source = rd, RES["LO"]
        elif name == "mthi":
            d.muldiv_operation, d.reads_rs = MD["MTHI"], 1
        elif name == "mtlo":
            d.muldiv_operation, d.reads_rs = MD["MTLO"], 1
        else:
            d.exception_kind = EXC["RI"]
        return d

    if op == 1:
        if rt not in REGIMM:
            d.exception_kind = EXC["RI"]
            return d
        cond, link = REGIMM[rt]
        d.branch_condition, d.reads_rs = BR[cond], 1
        if link:
            d.write_register, d.result_source = 31, RES["LINK"]
        return d

    if op == 0x10:
        if word >> 25 & 1:
            if funct == 0x10:
                d.cop0_operation = COP0["RFE"]
            else:
                d.exception_kind = EXC["RI"]
        elif rs == 0:
            d.cop0_operation, d.write_register, d.result_source = COP0["MFC0"], rt, RES["COP0"]
        elif rs == 4:
            d.cop0_operation, d.reads_rt = COP0["MTC0"], 1
        else:
            d.exception_kind = EXC["RI"]
        return d

    if op in (0x11, 0x12, 0x13, 0x31, 0x32, 0x33, 0x39, 0x3A, 0x3B):
        d.exception_kind = EXC["CPU"]
        return d

    name = OPCODE_NAME.get(op)
    if name == "j":
        d.jump_kind = JMP["IMM"]
    elif name == "jal":
        d.jump_kind, d.write_register, d.result_source = JMP["IMM"], 31, RES["LINK"]
    elif name in BRANCHES:
        cond = BRANCHES[name]
        d.branch_condition, d.reads_rs, d.reads_rt = BR[cond], 1, int(cond in ("EQ", "NE"))
    elif name in I_ALU:
        alu, signed, ovf = I_ALU[name]
        d.alu_control, d.operand_b_is_immediate, d.trap_on_overflow, d.write_register, d.reads_rs = ALU[alu], 1, ovf, rt, 1
        d.immediate = sext16(imm16) if signed else imm16
    elif name == "lui":
        d.alu_control, d.operand_b_is_immediate, d.write_register, d.immediate = ALU["LUI"], 1, rt, imm16
    elif name in LOADS:
        mem = LOADS[name]
        d.memory_operation, d.operand_b_is_immediate, d.write_register, d.result_source = MEM[mem], 1, rt, RES["MEM"]
        d.reads_rs, d.reads_rt = 1, int(mem in ("LWL", "LWR"))
    elif name in STORES:
        d.memory_operation, d.operand_b_is_immediate, d.reads_rs, d.reads_rt = MEM[STORES[name]], 1, 1, 1
    else:
        d.exception_kind = EXC["RI"]
    return d


async def check(dut: DUT, word: int) -> None:
    dut.instruction.value = word
    await Timer(1, unit="ns")
    expected = asdict(model(word))
    got = {name: int(getattr(dut, name).value) for name in expected}
    diff = {k: (got[k], expected[k]) for k in expected if got[k] != expected[k]}
    assert not diff, f"instruction {word:#010x}: (got, expected) {diff}"


def every_mnemonic(rng: random.Random) -> list[int]:
    def reg() -> int:
        return rng.getrandbits(5)

    words = [asm.r_type(f, reg(), reg(), reg(), reg()) for f in asm.R_FUNCT.values()]
    words += [asm.i_type(op, reg(), reg(), rng.getrandbits(16)) for op in asm.I_OPCODE.values()]
    words += [asm.j_type(op, rng.getrandbits(26)) for op in asm.J_OPCODE.values()]
    words += [asm.regimm(name, reg(), rng.getrandbits(16)) for name in asm.REGIMM_RT]
    words += [asm.mfc0(reg(), reg()), asm.mtc0(reg(), reg()), asm.rfe()]
    return words


@cocotb.test()
async def directed_examples(dut: DUT) -> None:
    examples = [
        (asm.r_type(asm.R_FUNCT["addu"], 3, 1, 2), {"write_register": 3, "reads_rs": 1, "reads_rt": 1}),
        (asm.i_type(asm.I_OPCODE["addi"], 1, 2, 0xFFFF),
         {"write_register": 2, "operand_b_is_immediate": 1, "immediate": 0xFFFF_FFFF, "trap_on_overflow": 1}),
        (asm.i_type(asm.I_OPCODE["ori"], 1, 2, 0xFFFF), {"write_register": 2, "immediate": 0x0000_FFFF}),
        (asm.i_type(asm.I_OPCODE["lui"], 7, 2, 0x1234), {"write_register": 2, "reads_rs": 0, "alu_control": ALU["LUI"]}),
        (asm.j_type(asm.J_OPCODE["jal"], 0x100), {"write_register": 31, "result_source": RES["LINK"]}),
        (asm.regimm("bgezal", 4, 8), {"write_register": 31, "branch_condition": BR["GEZ"]}),
        (asm.i_type(asm.I_OPCODE["sw"], 29, 31, 4), {"write_register": 0, "memory_operation": MEM["SW"]}),
        (asm.r_type(asm.R_FUNCT["sll"]), {"write_register": 0, "alu_control": ALU["SLL"]}),
        (0xFFFF_FFFF, {"exception_kind": EXC["RI"]}),
        (0x4400_0000, {"exception_kind": EXC["CPU"]}),
    ]
    for word, fields in examples:
        decoded = asdict(model(word))
        for k, v in fields.items():
            assert decoded[k] == v, f"model sanity {word:#010x} {k}"
        await check(dut, word)


@cocotb.test()
async def every_instruction(dut: DUT) -> None:
    rng = random.Random(0x2002)
    for _ in range(20):
        for word in every_mnemonic(rng):
            await check(dut, word)


@cocotb.test()
async def every_opcode_and_funct(dut: DUT) -> None:
    rng = random.Random(0x2003)
    for op in range(64):
        for _ in range(8):
            await check(dut, op << 26 | rng.getrandbits(26))
    for funct in range(64):
        await check(dut, funct | rng.getrandbits(20) << 6)
    for rt in range(32):
        await check(dut, 1 << 26 | rt << 16 | rng.getrandbits(16) | rng.getrandbits(5) << 21)
    for rs in range(32):
        await check(dut, 0x10 << 26 | rs << 21 | rng.getrandbits(21))


@cocotb.test()
async def random_words(dut: DUT) -> None:
    rng = random.Random(0x2004)
    for _ in range(3000):
        await check(dut, rng.getrandbits(32))
