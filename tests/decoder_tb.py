from __future__ import annotations

import os
import random
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

import cocotb
import mips_asm as asm
from cocotb.triggers import Timer
from mips_iss import TLB_REGISTERS, Profile
from pkg_consts import read_constants

if TYPE_CHECKING:
    from stubs.mips_decoder import MipsDecoder as DUT
else:
    DUT = Any

ALU = read_constants("ALU", "alu_op_t")
RESULT = read_constants("RESULT", "result_source_t")
MEMORY = read_constants("MEMORY", "memory_operation_t")
BRANCH = read_constants("BRANCH", "branch_condition_t")
JUMP = read_constants("JUMP", "jump_kind_t")
MULDIV = read_constants("MULDIV", "muldiv_operation_t")
EXCEPTION = read_constants("EXCEPTION", "exception_kind_t")
COP0 = read_constants("COP0", "cop0_operation_t")
PROFILE = Profile(os.environ.get("MIPSY_PROFILE", Profile.R2000.value))
HAS_TLB = PROFILE is Profile.R2000


@dataclass
class Decoded:
    alu_control: int = ALU["ADD"]
    operand_b_is_immediate: int = 0
    shift_amount_from_rs: int = 0
    immediate: int = 0
    write_register: int = 0
    reads_rs: int = 0
    reads_rt: int = 0
    result_source: int = RESULT["ALU"]
    memory_operation: int = MEMORY["NONE"]
    branch_condition: int = BRANCH["NONE"]
    jump_kind: int = JUMP["NONE"]
    muldiv_operation: int = MULDIV["NONE"]
    trap_on_overflow: int = 0
    exception_kind: int = EXCEPTION["NONE"]
    cop0_operation: int = COP0["NONE"]


REGISTER_ALU_MNEMONICS = {
    "add": ("ADD", 1), "addu": ("ADD", 0), "sub": ("SUB", 1), "subu": ("SUB", 0),
    "and": ("AND", 0), "or": ("OR", 0), "xor": ("XOR", 0), "nor": ("NOR", 0),
    "slt": ("SLT", 0), "sltu": ("SLTU", 0),
}
SHIFT_MNEMONICS = {
    "sll": ("SLL", 0), "srl": ("SRL", 0), "sra": ("SRA", 0),
    "sllv": ("SLL", 1), "srlv": ("SRL", 1), "srav": ("SRA", 1),
}
MULDIV_MNEMONICS = {"mult": "MULT", "multu": "MULTU", "div": "DIV", "divu": "DIVU"}
IMMEDIATE_ALU_MNEMONICS = {
    "addi": ("ADD", True, 1), "addiu": ("ADD", True, 0), "slti": ("SLT", True, 0),
    "sltiu": ("SLTU", True, 0), "andi": ("AND", False, 0), "ori": ("OR", False, 0),
    "xori": ("XOR", False, 0),
}
LOAD_MNEMONICS = {"lb": "LB", "lh": "LH", "lwl": "LWL", "lw": "LW", "lbu": "LBU", "lhu": "LHU", "lwr": "LWR"}
STORE_MNEMONICS = {"sb": "SB", "sh": "SH", "swl": "SWL", "sw": "SW", "swr": "SWR"}
BRANCH_MNEMONICS = {"beq": "EQ", "bne": "NE", "blez": "LEZ", "bgtz": "GTZ"}
REGIMM_CONDITIONS = {0x00: ("LTZ", False), 0x01: ("GEZ", False), 0x10: ("LTZ", True), 0x11: ("GEZ", True)}

MNEMONIC_BY_FUNCTION_CODE = {v: k for k, v in asm.FUNCTION_CODES.items()}
MNEMONIC_BY_OPCODE = {v: k for k, v in asm.IMMEDIATE_OPCODES.items()} | {v: k for k, v in asm.JUMP_OPCODES.items()}
COP0_MNEMONIC_BY_FUNCTION_CODE = {v: k for k, v in asm.COP0_FUNCTION_CODES.items()}


def sign_extend_16(value: int) -> int:
    return (value - 0x1_0000 if value & 0x8000 else value) & 0xFFFF_FFFF


def model(word: int) -> Decoded:
    opcode = word >> 26
    rs = (word >> 21) & 31
    rt = (word >> 16) & 31
    rd = (word >> 11) & 31
    function_code = word & 63
    immediate_field = word & 0xFFFF
    decoded = Decoded(immediate=sign_extend_16(immediate_field))

    if opcode == 0:
        name = MNEMONIC_BY_FUNCTION_CODE.get(function_code)
        if name in REGISTER_ALU_MNEMONICS:
            alu_name, traps = REGISTER_ALU_MNEMONICS[name]
            decoded.alu_control, decoded.trap_on_overflow, decoded.write_register, decoded.reads_rs, decoded.reads_rt = ALU[alu_name], traps, rd, 1, 1
        elif name in SHIFT_MNEMONICS:
            alu_name, amount_from_rs = SHIFT_MNEMONICS[name]
            decoded.alu_control, decoded.shift_amount_from_rs, decoded.write_register, decoded.reads_rs, decoded.reads_rt = ALU[alu_name], amount_from_rs, rd, amount_from_rs, 1
        elif name in MULDIV_MNEMONICS:
            decoded.muldiv_operation, decoded.reads_rs, decoded.reads_rt = MULDIV[MULDIV_MNEMONICS[name]], 1, 1
        elif name == "jr":
            decoded.jump_kind, decoded.reads_rs = JUMP["REGISTER"], 1
        elif name == "jalr":
            decoded.jump_kind, decoded.reads_rs, decoded.write_register, decoded.result_source = JUMP["REGISTER"], 1, rd, RESULT["LINK"]
        elif name == "syscall":
            decoded.exception_kind = EXCEPTION["SYSCALL"]
        elif name == "break":
            decoded.exception_kind = EXCEPTION["BREAK"]
        elif name == "mfhi":
            decoded.write_register, decoded.result_source = rd, RESULT["HI"]
        elif name == "mflo":
            decoded.write_register, decoded.result_source = rd, RESULT["LO"]
        elif name == "mthi":
            decoded.muldiv_operation, decoded.reads_rs = MULDIV["MTHI"], 1
        elif name == "mtlo":
            decoded.muldiv_operation, decoded.reads_rs = MULDIV["MTLO"], 1
        else:
            decoded.exception_kind = EXCEPTION["RESERVED_INSTRUCTION"]
        return decoded

    if opcode == 1:
        if rt not in REGIMM_CONDITIONS:
            decoded.exception_kind = EXCEPTION["RESERVED_INSTRUCTION"]
            return decoded
        condition, link = REGIMM_CONDITIONS[rt]
        decoded.branch_condition, decoded.reads_rs = BRANCH[condition], 1
        if link:
            decoded.write_register, decoded.result_source = 31, RESULT["LINK"]
        return decoded

    if opcode == 0x10:
        if word >> 25 & 1:
            mnemonic = COP0_MNEMONIC_BY_FUNCTION_CODE.get(function_code)
            if mnemonic and (HAS_TLB or mnemonic == "rfe"):
                decoded.cop0_operation = COP0[mnemonic.upper()]
            else:
                decoded.exception_kind = EXCEPTION["RESERVED_INSTRUCTION"]
        elif rs == 0 and not HAS_TLB and rd in TLB_REGISTERS:
            decoded.exception_kind = EXCEPTION["RESERVED_INSTRUCTION"]
        elif rs == 0 and PROFILE is Profile.PLAYSTATION and rd >= 16:
            decoded.alu_control, decoded.operand_b_is_immediate, decoded.write_register, decoded.immediate = ALU["LUI"], 1, rt, 0
        elif rs == 0:
            decoded.cop0_operation, decoded.write_register, decoded.result_source = COP0["MFC0"], rt, RESULT["COP0"]
        elif rs == 4:
            decoded.cop0_operation, decoded.reads_rt = COP0["MTC0"], 1
        else:
            decoded.exception_kind = EXCEPTION["RESERVED_INSTRUCTION"]
        return decoded

    if opcode in (0x11, 0x12, 0x13, 0x31, 0x32, 0x33, 0x39, 0x3A, 0x3B) or (
        PROFILE is Profile.PLAYSTATION and opcode in (0x30, 0x38)
    ):
        decoded.exception_kind = EXCEPTION["COPROCESSOR_UNUSABLE"]
        return decoded

    name = MNEMONIC_BY_OPCODE.get(opcode)
    if name == "j":
        decoded.jump_kind = JUMP["IMMEDIATE"]
    elif name == "jal":
        decoded.jump_kind, decoded.write_register, decoded.result_source = JUMP["IMMEDIATE"], 31, RESULT["LINK"]
    elif name in BRANCH_MNEMONICS:
        condition = BRANCH_MNEMONICS[name]
        decoded.branch_condition, decoded.reads_rs, decoded.reads_rt = BRANCH[condition], 1, int(condition in ("EQ", "NE"))
    elif name in IMMEDIATE_ALU_MNEMONICS:
        alu_name, signed, traps = IMMEDIATE_ALU_MNEMONICS[name]
        decoded.alu_control, decoded.operand_b_is_immediate, decoded.trap_on_overflow, decoded.write_register, decoded.reads_rs = ALU[alu_name], 1, traps, rt, 1
        decoded.immediate = sign_extend_16(immediate_field) if signed else immediate_field
    elif name == "lui":
        decoded.alu_control, decoded.operand_b_is_immediate, decoded.write_register, decoded.immediate = ALU["LUI"], 1, rt, immediate_field
    elif name in LOAD_MNEMONICS:
        memory_name = LOAD_MNEMONICS[name]
        decoded.memory_operation, decoded.operand_b_is_immediate, decoded.write_register, decoded.result_source = MEMORY[memory_name], 1, rt, RESULT["MEMORY"]
        decoded.reads_rs, decoded.reads_rt = 1, int(memory_name in ("LWL", "LWR"))
    elif name in STORE_MNEMONICS:
        decoded.memory_operation, decoded.operand_b_is_immediate, decoded.reads_rs, decoded.reads_rt = MEMORY[STORE_MNEMONICS[name]], 1, 1, 1
    else:
        decoded.exception_kind = EXCEPTION["RESERVED_INSTRUCTION"]
    return decoded


async def check(dut: DUT, word: int) -> None:
    dut.instruction.value = word
    await Timer(1, unit="ns")
    expected = asdict(model(word))
    got = {name: int(getattr(dut, name).value) for name in expected}
    diff = {k: (got[k], expected[k]) for k in expected if got[k] != expected[k]}
    assert not diff, f"instruction {word:#010x}: (got, expected) {diff}"


def every_mnemonic(randomizer: random.Random) -> list[int]:
    def random_register() -> int:
        return randomizer.getrandbits(5)

    words = [asm.r_type(f, random_register(), random_register(), random_register(), random_register()) for f in asm.FUNCTION_CODES.values()]
    words += [asm.i_type(opcode, random_register(), random_register(), randomizer.getrandbits(16)) for opcode in asm.IMMEDIATE_OPCODES.values()]
    words += [asm.j_type(opcode, randomizer.getrandbits(26)) for opcode in asm.JUMP_OPCODES.values()]
    words += [asm.regimm(name, random_register(), randomizer.getrandbits(16)) for name in asm.REGIMM_CONDITION_CODES]
    words += [asm.mfc0(random_register(), random_register()), asm.mtc0(random_register(), random_register())]
    words += [asm.cop0_function(mnemonic) for mnemonic in asm.COP0_FUNCTION_CODES]
    return words


@cocotb.test()
async def directed_examples(dut: DUT) -> None:
    examples = [
        (asm.r_type(asm.FUNCTION_CODES["addu"], 3, 1, 2), {"write_register": 3, "reads_rs": 1, "reads_rt": 1}),
        (asm.i_type(asm.IMMEDIATE_OPCODES["addi"], 1, 2, 0xFFFF),
         {"write_register": 2, "operand_b_is_immediate": 1, "immediate": 0xFFFF_FFFF, "trap_on_overflow": 1}),
        (asm.i_type(asm.IMMEDIATE_OPCODES["ori"], 1, 2, 0xFFFF), {"write_register": 2, "immediate": 0x0000_FFFF}),
        (asm.i_type(asm.IMMEDIATE_OPCODES["lui"], 7, 2, 0x1234), {"write_register": 2, "reads_rs": 0, "alu_control": ALU["LUI"]}),
        (asm.j_type(asm.JUMP_OPCODES["jal"], 0x100), {"write_register": 31, "result_source": RESULT["LINK"]}),
        (asm.regimm("bgezal", 4, 8), {"write_register": 31, "branch_condition": BRANCH["GEZ"]}),
        (asm.i_type(asm.IMMEDIATE_OPCODES["sw"], 29, 31, 4), {"write_register": 0, "memory_operation": MEMORY["SW"]}),
        (asm.r_type(asm.FUNCTION_CODES["sll"]), {"write_register": 0, "alu_control": ALU["SLL"]}),
        (0xFFFF_FFFF, {"exception_kind": EXCEPTION["RESERVED_INSTRUCTION"]}),
        (0x4400_0000, {"exception_kind": EXCEPTION["COPROCESSOR_UNUSABLE"]}),
    ]
    if PROFILE is Profile.PLAYSTATION:
        examples += [
            (asm.mfc0(5, 0), {"exception_kind": EXCEPTION["RESERVED_INSTRUCTION"], "cop0_operation": COP0["NONE"]}),
            (asm.mfc0(5, 10), {"exception_kind": EXCEPTION["RESERVED_INSTRUCTION"], "write_register": 0}),
            (asm.mfc0(5, 12), {"cop0_operation": COP0["MFC0"], "write_register": 5, "result_source": RESULT["COP0"]}),
            (asm.mfc0(5, 16), {"cop0_operation": COP0["NONE"], "write_register": 5, "alu_control": ALU["LUI"],
                               "operand_b_is_immediate": 1, "immediate": 0, "reads_rs": 0}),
            (asm.mtc0(5, 0), {"cop0_operation": COP0["MTC0"], "exception_kind": EXCEPTION["NONE"]}),
            (asm.cop0_function("tlbwi"), {"exception_kind": EXCEPTION["RESERVED_INSTRUCTION"], "cop0_operation": COP0["NONE"]}),
            (asm.cop0_function("rfe"), {"cop0_operation": COP0["RFE"]}),
            (0xC000_0000, {"exception_kind": EXCEPTION["COPROCESSOR_UNUSABLE"]}),
            (0xE000_0000, {"exception_kind": EXCEPTION["COPROCESSOR_UNUSABLE"]}),
        ]
    for word, fields in examples:
        decoded = asdict(model(word))
        for k, v in fields.items():
            assert decoded[k] == v, f"model sanity {word:#010x} {k}"
        await check(dut, word)


@cocotb.test()
async def every_instruction(dut: DUT) -> None:
    randomizer = random.Random(0x2002)
    for _ in range(20):
        for word in every_mnemonic(randomizer):
            await check(dut, word)


@cocotb.test()
async def every_opcode_and_funct(dut: DUT) -> None:
    randomizer = random.Random(0x2003)
    for opcode in range(64):
        for _ in range(8):
            await check(dut, opcode << 26 | randomizer.getrandbits(26))
    for function_code in range(64):
        await check(dut, function_code | randomizer.getrandbits(20) << 6)
    for rt in range(32):
        await check(dut, 1 << 26 | rt << 16 | randomizer.getrandbits(16) | randomizer.getrandbits(5) << 21)
    for rs in range(32):
        await check(dut, 0x10 << 26 | rs << 21 | randomizer.getrandbits(21))


@cocotb.test()
async def random_words(dut: DUT) -> None:
    randomizer = random.Random(0x2004)
    for _ in range(3000):
        await check(dut, randomizer.getrandbits(32))
