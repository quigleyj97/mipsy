"""Batched instruction programs with expected values independent of the ISS."""

from collections.abc import Iterator
from itertools import product

MASK = 0xFFFF_FFFF
OPERANDS = (
    0, 1, MASK, 0x7FFF_FFFF, 0x8000_0000, 0x8000_0001,
    0x7FFF, 0x8000, 0xFFFF, 0xFFFF_0000, 0xAAAA_AAAA, 0x5555_5555,
)
IMMEDIATES = (0, 1, 0x7FFF, 0x8000, 0x8001, 0xAAAA, 0x5555, 0xFFFF)
SENTINEL = 0xBAD0_F00D


def signed(value: int, bits: int = 32) -> int:
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def checked(value: int) -> int | None:
    """None denotes an expected arithmetic overflow, leaving the destination intact."""
    return value if -(1 << 31) <= value < (1 << 31) else None


def arithmetic_vectors() -> Iterator[tuple[str, int | None]]:
    for a, b in product(OPERANDS, repeat=2):
        x, y = signed(a), signed(b)
        for op, result in (
            ("add", checked(x + y)), ("addu", a + b), ("sub", checked(x - y)), ("subu", a - b),
            ("slt", int(x < y)), ("sltu", int(a < b)), ("and", a & b), ("or", a | b),
            ("xor", a ^ b), ("nor", ~(a | b)), ("sllv", a << (b % 32)),
            ("srlv", a >> (b % 32)), ("srav", x >> (b % 32)),
        ):
            yield f"li $t0, {a:#x}\nli $t1, {b:#x}\n{op} $t2, $t0, $t1", result

    for a, imm in product(OPERANDS, IMMEDIATES):
        x, y = signed(a), signed(imm, 16)
        for op, result in (
            ("addi", checked(x + y)), ("addiu", a + y), ("slti", int(x < y)),
            ("sltiu", int(a < (y & MASK))), ("andi", a & imm), ("ori", a | imm), ("xori", a ^ imm),
        ):
            yield f"li $t0, {a:#x}\n{op} $t2, $t0, {imm:#x}", result
    for imm in IMMEDIATES:
        yield f"lui $t2, {imm:#x}", imm << 16
    for a, n in product(OPERANDS, range(32)):
        for op, result in (("sll", a << n), ("srl", a >> n), ("sra", signed(a) >> n)):
            yield f"li $t0, {a:#x}\n{op} $t2, $t0, {n}", result


def muldiv_vectors() -> Iterator[tuple[str, int, int]]:
    for a, b in product(OPERANDS, repeat=2):
        for suffix, x, y in (("", signed(a), signed(b)), ("u", a, b)):
            setup = f"li $t0, {a:#x}\nli $t1, {b:#x}\n"
            value = x * y
            yield setup + f"mult{suffix} $t0, $t1", value >> 32, value & MASK
            if y == 0 or (x == -(1 << 31) and y == -1):
                continue
            # Adjust Python's floor division to truncate toward zero.
            quotient, remainder = divmod(x, y)
            if quotient < 0 and remainder:
                quotient += 1
                remainder -= y
            yield setup + f"div{suffix} $t0, $t1", remainder, quotient


def hazard_programs(big_endian: bool, load_delay: bool = False) -> Iterator[tuple[str, str]]:
    """Each producer puts the address of a local label in $ra.

    That gives every consumer a usable pointer, code target and nonzero operand.
    Store each outcome separately so later writes cannot hide a bad dependency.
    """
    left = 1 if big_endian else 2
    right = 2 if big_endian else 1
    producers = {
        "addu": "addu $ra, $s0, $0",
        "addiu": "addiu $ra, $s0, 0",
        "lw": "sw $s0, 0x4000($0)\nlw $ra, 0x4000($0)",
        "lwl": f"""srl $t0, $s0, 8
            sw $t0, 0x4000($0)
            andi $ra, $s0, 255
            lwl $ra, {0x4000 + left}($0)""",
        "lwr": f"""sll $t0, $s0, 8
            sw $t0, 0x4000($0)
            srl $ra, $s0, 24
            sll $ra, $ra, 24
            lwr $ra, {0x4000 + right}($0)""",
        "mfhi": "mthi $s0\nmfhi $ra",
        "mflo": "mtlo $s0\nmflo $ra",
        "mfc0": "mtc0 $s0, $14\nmfc0 $ra, $14",
        "jal": "",
    }
    consumers = (
        "addu $v0, $ra, $ra",
        "sw $ra, 0x4004($0)\nlw $v0, 0x4004($0)",
        "sw $s0, 0x4000($ra)\nlw $v0, 0x4000($s0)",
        "beq $ra, $s0, target{n}\nnop",
        "jr $ra\nnop",
        "jalr $s1, $ra\nnop",
        "mtc0 $ra, $14\nmfc0 $v0, $14",
    )
    delayed_producers = {"lw", "lwl", "lwr", "mfc0"} if load_delay else set()
    for name, producer in producers.items():
        lines = []
        first_gap = 1 if name in delayed_producers else 0
        for n, (consumer, gap) in enumerate(product(consumers, range(first_gap, 4))):
            # For JAL, target is PC+8. Its mandatory slot precedes the gap.
            jump = "jal" if name == "jal" else "b"
            lines.extend([
                "move $v0, $0", "move $ra, $0", f"la $s0, target{n}",
                f"{jump} produce{n}", "nop",
                f"target{n}: move $v0, $s0", f"b done{n}", "nop",
                f"produce{n}:", producer, *(["nop"] * gap), consumer.format(n=n),
                f"done{n}: sw $v0, {0x4100 + 4 * n}($0)",
            ])
        yield name, "\n".join(lines)
