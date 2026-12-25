from __future__ import annotations

FUNCTION_CODES = {
    "sll": 0x00, "srl": 0x02, "sra": 0x03, "sllv": 0x04, "srlv": 0x06, "srav": 0x07,
    "jr": 0x08, "jalr": 0x09, "syscall": 0x0C, "break": 0x0D,
    "mfhi": 0x10, "mthi": 0x11, "mflo": 0x12, "mtlo": 0x13,
    "mult": 0x18, "multu": 0x19, "div": 0x1A, "divu": 0x1B,
    "add": 0x20, "addu": 0x21, "sub": 0x22, "subu": 0x23,
    "and": 0x24, "or": 0x25, "xor": 0x26, "nor": 0x27, "slt": 0x2A, "sltu": 0x2B,
}

REGIMM_CONDITION_CODES = {"bltz": 0x00, "bgez": 0x01, "bltzal": 0x10, "bgezal": 0x11}

IMMEDIATE_OPCODES = {
    "beq": 0x04, "bne": 0x05, "blez": 0x06, "bgtz": 0x07,
    "addi": 0x08, "addiu": 0x09, "slti": 0x0A, "sltiu": 0x0B,
    "andi": 0x0C, "ori": 0x0D, "xori": 0x0E, "lui": 0x0F,
    "lb": 0x20, "lh": 0x21, "lwl": 0x22, "lw": 0x23, "lbu": 0x24, "lhu": 0x25, "lwr": 0x26,
    "sb": 0x28, "sh": 0x29, "swl": 0x2A, "sw": 0x2B, "swr": 0x2E,
}

JUMP_OPCODES = {"j": 0x02, "jal": 0x03}

COP0_FUNCTION_CODES = {"tlbr": 0x01, "tlbwi": 0x02, "tlbwr": 0x06, "tlbp": 0x08, "rfe": 0x10}

COP2_MOVE_CODES = {"mfc2": 0x00, "cfc2": 0x02, "mtc2": 0x04, "ctc2": 0x06}
COP2_BRANCH_CONDITIONS = {"bc2f": 0, "bc2t": 1}
COP2_MEMORY_OPCODES = {"lwc2": 0x32, "swc2": 0x3A}


def r_type(function_code: int, rd: int = 0, rs: int = 0, rt: int = 0, shift_amount: int = 0) -> int:
    return (rs & 31) << 21 | (rt & 31) << 16 | (rd & 31) << 11 | (shift_amount & 31) << 6 | function_code


def i_type(opcode: int, rs: int, rt: int, immediate: int) -> int:
    return opcode << 26 | (rs & 31) << 21 | (rt & 31) << 16 | (immediate & 0xFFFF)


def j_type(opcode: int, target: int) -> int:
    return opcode << 26 | (target & 0x03FF_FFFF)


def regimm(name: str, rs: int, offset: int) -> int:
    return i_type(0x01, rs, REGIMM_CONDITION_CODES[name], offset)


def mfc0(rt: int, rd: int) -> int:
    return 0x10 << 26 | 0x00 << 21 | (rt & 31) << 16 | (rd & 31) << 11


def mtc0(rt: int, rd: int) -> int:
    return 0x10 << 26 | 0x04 << 21 | (rt & 31) << 16 | (rd & 31) << 11


def cop0_function(mnemonic: str) -> int:
    return 0x10 << 26 | 1 << 25 | COP0_FUNCTION_CODES[mnemonic]


def cop2_move(mnemonic: str, rt: int, rd: int) -> int:
    return 0x12 << 26 | COP2_MOVE_CODES[mnemonic] << 21 | (rt & 31) << 16 | (rd & 31) << 11


def cop2_command(command: int) -> int:
    return 0x12 << 26 | 1 << 25 | (command & 0x1FF_FFFF)


def cop2_branch(mnemonic: str, offset: int) -> int:
    return 0x12 << 26 | 0x08 << 21 | COP2_BRANCH_CONDITIONS[mnemonic] << 16 | (offset & 0xFFFF)


REGISTER_NAMES = [
    "zero", "at", "v0", "v1", "a0", "a1", "a2", "a3",
    "t0", "t1", "t2", "t3", "t4", "t5", "t6", "t7",
    "s0", "s1", "s2", "s3", "s4", "s5", "s6", "s7",
    "t8", "t9", "k0", "k1", "gp", "sp", "fp", "ra",
]

THREE_REGISTER = {"add", "addu", "sub", "subu", "and", "or", "xor", "nor", "slt", "sltu"}
SHIFT_BY_IMMEDIATE = {"sll", "srl", "sra"}
SHIFT_BY_REGISTER = {"sllv", "srlv", "srav"}
IMMEDIATE_ARITHMETIC = {"addi", "addiu", "slti", "sltiu", "andi", "ori", "xori"}
MEMORY_ACCESS = {"lb", "lh", "lwl", "lw", "lbu", "lhu", "lwr", "sb", "sh", "swl", "sw", "swr"}
COMPARE_BRANCHES = {"beq", "bne"}
ZERO_BRANCHES = {"blez", "bgtz"}


def register(token: str) -> int:
    name = token.strip().removeprefix("$")
    index = int(name) if name.isdigit() else REGISTER_NAMES.index(name)
    if not 0 <= index < 32:
        raise ValueError(f"bad register {token!r}")
    return index


def number(token: str) -> int:
    return int(token.strip(), 0)


def split_memory_operand(token: str) -> tuple[int, int]:
    offset, base = token.strip().rstrip(")").split("(")
    return number(offset) if offset.strip() else 0, register(base)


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


def encode(mnemonic: str, operands: list[str], pc: int, labels: dict[str, int]) -> int:
    def offset_to(label: str) -> int:
        return ((labels[label.strip()] - (pc + 4)) >> 2) & 0xFFFF

    if mnemonic == "la.hi":
        return i_type(IMMEDIATE_OPCODES["lui"], 0, register(operands[0]), labels[operands[1]] >> 16)
    if mnemonic == "la.lo":
        return i_type(IMMEDIATE_OPCODES["ori"], register(operands[0]), register(operands[0]), labels[operands[1]])
    if mnemonic == ".word":
        return number(operands[0]) & 0xFFFF_FFFF
    if mnemonic in THREE_REGISTER:
        return r_type(FUNCTION_CODES[mnemonic], register(operands[0]), register(operands[1]), register(operands[2]))
    if mnemonic in SHIFT_BY_IMMEDIATE:
        return r_type(FUNCTION_CODES[mnemonic], register(operands[0]), 0, register(operands[1]), number(operands[2]))
    if mnemonic in SHIFT_BY_REGISTER:
        return r_type(FUNCTION_CODES[mnemonic], register(operands[0]), register(operands[2]), register(operands[1]))
    if mnemonic == "jr":
        return r_type(FUNCTION_CODES["jr"], 0, register(operands[0]))
    if mnemonic == "jalr":
        rd, rs = (31, register(operands[0])) if len(operands) == 1 else (register(operands[0]), register(operands[1]))
        return r_type(FUNCTION_CODES["jalr"], rd, rs)
    if mnemonic in ("mfhi", "mflo"):
        return r_type(FUNCTION_CODES[mnemonic], register(operands[0]))
    if mnemonic in ("mthi", "mtlo"):
        return r_type(FUNCTION_CODES[mnemonic], 0, register(operands[0]))
    if mnemonic in ("mult", "multu", "div", "divu"):
        return r_type(FUNCTION_CODES[mnemonic], 0, register(operands[0]), register(operands[1]))
    if mnemonic in ("syscall", "break"):
        return r_type(FUNCTION_CODES[mnemonic]) | (number(operands[0]) << 6 if operands else 0)
    if mnemonic in IMMEDIATE_ARITHMETIC:
        return i_type(IMMEDIATE_OPCODES[mnemonic], register(operands[1]), register(operands[0]), number(operands[2]))
    if mnemonic == "lui":
        return i_type(IMMEDIATE_OPCODES["lui"], 0, register(operands[0]), number(operands[1]))
    if mnemonic in MEMORY_ACCESS:
        offset, base = split_memory_operand(operands[1])
        return i_type(IMMEDIATE_OPCODES[mnemonic], base, register(operands[0]), offset)
    if mnemonic in COMPARE_BRANCHES:
        return i_type(IMMEDIATE_OPCODES[mnemonic], register(operands[0]), register(operands[1]), offset_to(operands[2]))
    if mnemonic in ZERO_BRANCHES:
        return i_type(IMMEDIATE_OPCODES[mnemonic], register(operands[0]), 0, offset_to(operands[1]))
    if mnemonic in REGIMM_CONDITION_CODES:
        return regimm(mnemonic, register(operands[0]), offset_to(operands[1]))
    if mnemonic in JUMP_OPCODES:
        return j_type(JUMP_OPCODES[mnemonic], labels[operands[0].strip()] >> 2)
    if mnemonic == "mfc0":
        return mfc0(register(operands[0]), register(operands[1]))
    if mnemonic == "mtc0":
        return mtc0(register(operands[0]), register(operands[1]))
    if mnemonic in COP0_FUNCTION_CODES:
        return cop0_function(mnemonic)
    if mnemonic in COP2_MOVE_CODES:
        return cop2_move(mnemonic, register(operands[0]), register(operands[1]))
    if mnemonic == "cop2":
        return cop2_command(number(operands[0]))
    if mnemonic in COP2_BRANCH_CONDITIONS:
        return cop2_branch(mnemonic, offset_to(operands[0]))
    if mnemonic in COP2_MEMORY_OPCODES:
        offset, base = split_memory_operand(operands[1])
        return i_type(COP2_MEMORY_OPCODES[mnemonic], base, register(operands[0]), offset)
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
        operands = [operand.strip() for operand in rest.split(",")] if rest.strip() else []
        if mnemonic.lower() == ".org":
            pc = number(operands[0])
            if pc < base or any(pc <= address for address, _, _ in instructions):
                raise ValueError(f".org {pc:#x} moves backwards")
            continue
        for expanded in expand(mnemonic.lower(), operands):
            instructions.append((pc, *expanded))
            pc += 4
    words = {address: encode(mnemonic, operands, address, labels) for address, mnemonic, operands in instructions}
    end = max(words, default=base - 4) + 4
    return [words.get(address, 0) for address in range(base, end, 4)]


def firmware_package(words: list[int]) -> str:
    entries = ",\n".join(f'        {index} => x"{word:08x}"' for index, word in enumerate(words))
    return f"""library ieee;
use ieee.std_logic_1164.all;

package mipsy_firmware_pkg is

    type firmware_words_t is array (natural range <>) of std_ulogic_vector(31 downto 0);

    constant FIRMWARE: firmware_words_t(0 to {len(words) - 1}) := (
{entries}
    );

end package mipsy_firmware_pkg;
"""
