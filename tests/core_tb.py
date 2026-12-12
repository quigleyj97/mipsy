from __future__ import annotations

import os
import random
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.clock import Clock
from cocotb.handle import LogicArrayObject
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge
from mips_asm import assemble
from mips_iss import Machine, Memory

if TYPE_CHECKING:
    from stubs.mips_core import MipsCore as DUT
else:
    DUT = Any

BIG_ENDIAN = os.environ["MIPSY_BIG_ENDIAN"] == "1"
RESET_VECTOR = 0xBFC0_0000
DATA_BASE = 0x4000
DUMP_BASE = 0x7000
HALT_ADDRESS = 0x7FFC
MAX_CYCLES = 20_000

PROLOGUE = "\n".join(f"move ${register}, $0" for register in range(1, 32)) + "\nmthi $0\nmtlo $0"
EPILOGUE = "\n".join(f"sw ${register}, {DUMP_BASE + 4 * register}($0)" for register in range(1, 32)) + f"""
sw $0, {HALT_ADDRESS}($0)
halt: j halt
nop
"""


def read_or_zero(signal: LogicArrayObject) -> int:
    value = signal.value
    return value.to_unsigned() if value.is_resolvable else 0


def build_memory(program: str, data: dict[int, int]) -> Memory:
    memory = Memory(BIG_ENDIAN)
    memory.load_words(RESET_VECTOR, assemble(f"{PROLOGUE}\n{program}\n{EPILOGUE}", RESET_VECTOR))
    for address, word in data.items():
        memory.write(address, 4, word)
    return memory


async def run_dut(dut: DUT, memory: Memory) -> int:
    clock = Clock(dut.clk, 10, unit="ns")
    clock.start(start_high=False)
    try:
        return await clocked_run(dut, memory)
    finally:
        clock.stop()


async def clocked_run(dut: DUT, memory: Memory) -> int:
    reset_cycles = 3
    dut.reset.value = 1
    dut.instruction_data.value = 0
    dut.data_read_data.value = 0

    for cycle in range(MAX_CYCLES):
        await FallingEdge(dut.clk)
        instruction_address = read_or_zero(dut.instruction_address)
        data_address = read_or_zero(dut.data_address)
        enables = read_or_zero(dut.data_byte_enable) if cycle >= reset_cycles else 0
        write_data = read_or_zero(dut.data_write_data)
        await RisingEdge(dut.clk)
        if enables:
            memory.bus_write(data_address, enables, write_data)
            if data_address & ~3 == HALT_ADDRESS:
                await ClockCycles(dut.clk, 4)
                return cycle - reset_cycles
        dut.instruction_data.value = memory.bus_read(instruction_address)
        dut.data_read_data.value = memory.bus_read(data_address)
        dut.reset.value = int(cycle + 1 < reset_cycles)
    raise AssertionError(f"no halt after {MAX_CYCLES} cycles")


async def check_program(dut: DUT, program: str, data: dict[int, int] | None = None) -> Memory:
    data = data or {}
    reference = build_memory(program, data)
    machine = Machine(reference, RESET_VECTOR, HALT_ADDRESS)
    machine.run(MAX_CYCLES)

    hardware = build_memory(program, data)
    cycles = await run_dut(dut, hardware)
    dut._log.info(f"{machine.retired} instructions in {cycles} cycles")

    expected, got = reference.nonzero(), hardware.nonzero()
    differences = sorted(set(expected) ^ set(got) | {a for a in expected if got.get(a) != expected[a]})
    report = [f"{a:#010x}: got {got.get(a, 0):#04x}, expected {expected.get(a, 0):#04x}" for a in differences]
    assert not differences, "memory differs from the reference model:\n" + "\n".join(report[:40])
    return reference


def dumped_register(memory: Memory, register: int) -> int:
    return memory.read(DUMP_BASE + 4 * register, 4)


@cocotb.test()
async def forwarding_chain(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $t0, 0x12345678
        addiu $t1, $t0, 1
        addu $t2, $t1, $t0
        sll $t3, $t2, 4
        srav $t4, $t3, $t1
        xor $t5, $t4, $t3
        lui $t6, 0xdead
        or $t6, $t6, $t5
        sw $t6, 0x4000($0)
        lw $t7, 0x4000($0)
        addu $s0, $t7, $t7
        add $s1, $s0, $t0
        sub $s2, $s1, $t1
        slt $s3, $s2, $s1
        sltu $s4, $s1, $s2
        nor $s5, $s4, $s3
        sra $s6, $s5, 31
        srl $s7, $s5, 31
    """)
    assert dumped_register(memory, 9) == 0x1234_5679


@cocotb.test()
async def load_use_and_branch_on_load(dut: DUT) -> None:
    await check_program(dut, """
        li $a0, 7
        sw $a0, 0x4000($0)
        lw $a1, 0x4000($0)
        beq $a1, $a0, same
        addiu $v0, $0, 1
        addiu $v0, $v0, 100
    same:
        lw $a2, 0x4000($0)
        addu $a3, $a2, $a2
        bne $a3, $a0, different
        addiu $v1, $a3, 3
        addiu $v1, $v1, 200
    different:
        lw $t1, 0x4000($0)
        addiu $t2, $t1, 1
        la $t4, back
        sw $t4, 0x4010($0)
        lw $t5, 0x4010($0)
        jr $t5
        addiu $t6, $t5, 0
        addiu $t7, $0, 99
    back:
        addiu $s0, $t6, 1
    """)


@cocotb.test()
async def every_branch_condition(dut: DUT) -> None:
    conditions = [
        ("beq $s0, $s1", "bne $s0, $s1"),
        ("blez $s0", "bgtz $s0"),
        ("bltz $s0", "bgez $s0"),
        ("bltzal $s0", "bgezal $s0"),
    ]
    values = [(0, 0), (5, 5), (5, 6), (0xFFFF_FFFF, 1), (0x8000_0000, 0)]
    lines = []
    label = 0
    for left, right in values:
        lines += [f"li $s0, {left}", f"li $s1, {right}"]
        for pair in conditions:
            for branch in pair:
                lines += [
                    f"{branch}, skip{label}",
                    "addiu $t0, $t0, 1",
                    "addiu $t1, $t1, 1",
                    f"skip{label}: sll $t2, $t2, 1",
                    "addu $t2, $t2, $t1",
                    "addu $t3, $t3, $ra",
                ]
                label += 1
    await check_program(dut, "\n".join(lines))


@cocotb.test()
async def calls_and_loops(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $a0, 10
        jal sum
        addiu $s0, $0, 5
        move $s1, $v0
        la $t9, leaf
        jalr $s2, $t9
        nop
        b done
        nop
    sum:
        move $v0, $0
    loop:
        addu $v0, $v0, $a0
        addiu $a0, $a0, -1
        bgtz $a0, loop
        nop
        jr $ra
        nop
    leaf:
        addiu $s3, $s3, 42
        jr $s2
        addiu $s4, $s4, 1
    done:
        addiu $s5, $s0, 0
    """)
    assert dumped_register(memory, 17) == 55
    assert dumped_register(memory, 19) == 42


@cocotb.test()
async def byte_half_and_unaligned(dut: DUT) -> None:
    data = {0x4000: 0x8081_7F01, 0x4004: 0xFEDC_BA98, 0x4008: 0x0123_4567}
    lines = []
    for offset in range(4):
        lines += [f"lb $t0, {0x4000 + offset}($0)", f"lbu $t1, {0x4000 + offset}($0)",
                  "addu $s0, $s0, $t0", "xor $s1, $s1, $t1"]
    for offset in (0, 2):
        lines += [f"lh $t0, {0x4004 + offset}($0)", f"lhu $t1, {0x4004 + offset}($0)",
                  "addu $s2, $s2, $t0", "xor $s3, $s3, $t1"]
    for start in range(4):
        left, right = (start, start + 3) if BIG_ENDIAN else (start + 3, start)
        lines += ["li $t2, 0x11223344", f"lwl $t2, {0x4004 + left}($0)", f"lwr $t2, {0x4004 + right}($0)",
                  f"sw $t2, {0x4100 + 4 * start}($0)", f"swl $t2, {0x4201 + start}($0)",
                  f"swr $t2, {0x4211 + start}($0)", f"sb $t2, {0x4220 + start}($0)",
                  f"sh $t2, {0x4230 + 2 * (start & 1)}($0)"]
    await check_program(dut, "\n".join(lines), data)


@cocotb.test()
async def multiply_and_divide(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $s0, -7
        li $s1, 3
        mult $s0, $s1
        mflo $t0
        mfhi $t1
        multu $s0, $s1
        mfhi $t2
        mflo $t3
        div $s0, $s1
        mflo $t4
        mfhi $t5
        divu $s0, $s1
        addiu $s2, $s1, 1
        mflo $t6
        mfhi $t7
        mthi $s0
        mtlo $s1
        mfhi $t8
        mflo $t9
        div $s0, $0
        mflo $a0
        mfhi $a1
        li $s3, 0x10000
        mult $s3, $s3
        lw $a2, 0x4000($0)
        mfhi $a3
        addu $v0, $a3, $a2
        mult $s3, $s1
        mult $s1, $s1
        mflo $v1
    """)
    assert dumped_register(memory, 8) == (-21) & 0xFFFF_FFFF
    assert dumped_register(memory, 12) == (-2) & 0xFFFF_FFFF
    assert dumped_register(memory, 7) == 1


def random_program(randomizer: random.Random, length: int) -> tuple[str, dict[int, int]]:
    def random_register() -> str:
        return f"${randomizer.randrange(1, 32)}"

    def arith() -> str:
        kind = randomizer.randrange(6)
        if kind == 5:
            mnemonic = randomizer.choice(["mult", "multu", "div", "divu", "mfhi", "mflo", "mthi", "mtlo"])
            if mnemonic in ("mfhi", "mflo", "mthi", "mtlo"):
                return f"{mnemonic} {random_register()}"
            return f"{mnemonic} {random_register()}, {random_register()}"
        if kind == 0:
            mnemonic = randomizer.choice(["addu", "subu", "and", "or", "xor", "nor", "slt", "sltu", "sllv", "srlv", "srav"])
            return f"{mnemonic} {random_register()}, {random_register()}, {random_register()}"
        if kind == 1:
            mnemonic = randomizer.choice(["addiu", "slti", "sltiu", "andi", "ori", "xori"])
            return f"{mnemonic} {random_register()}, {random_register()}, {randomizer.randrange(-0x8000, 0x8000) if mnemonic in ('addiu', 'slti', 'sltiu') else randomizer.randrange(0x10000)}"
        if kind == 2:
            return f"{randomizer.choice(['sll', 'srl', 'sra'])} {random_register()}, {random_register()}, {randomizer.randrange(32)}"
        if kind == 3:
            return f"lui {random_register()}, {randomizer.randrange(0x10000)}"
        mnemonic = randomizer.choice(["lb", "lbu", "lh", "lhu", "lw", "lwl", "lwr", "sb", "sh", "sw", "swl", "swr"])
        size = {"lh": 2, "lhu": 2, "sh": 2, "lw": 4, "sw": 4}.get(mnemonic, 1)
        return f"{mnemonic} {random_register()}, {DATA_BASE + randomizer.randrange(0, 0x400, size)}($0)"

    lines = [f"li ${n}, {randomizer.getrandbits(32)}" for n in range(1, 32)]
    label = 0
    while len(lines) < length:
        kind = randomizer.randrange(10)
        if kind < 6:
            lines.append(arith())
        elif kind < 8:
            base = randomizer.randrange(1, 32)
            mnemonic = randomizer.choice(["lb", "lbu", "lh", "lhu", "lw", "lwl", "lwr", "sb", "sh", "sw", "swl", "swr"])
            size = {"lh": 2, "lhu": 2, "sh": 2, "lw": 4, "sw": 4}.get(mnemonic, 1)
            mask = 0x3FF & ~(size - 1)
            lines += [f"andi ${base}, {random_register()}, {mask}", f"{mnemonic} {random_register()}, {DATA_BASE}(${base})"]
        else:
            branch = randomizer.choice(["beq {rs}, {rt}", "bne {rs}, {rt}", "blez {rs}", "bgtz {rs}", "bltz {rs}",
                                 "bgez {rs}", "bltzal {rs}", "bgezal {rs}", "j", "jal"])
            target = f"skip{label}"
            text = branch.format(rs=random_register(), rt=random_register())
            lines.append(f"{text}, {target}" if branch not in ("j", "jal") else f"{text} {target}")
            lines.append(arith())
            lines += [arith() for _ in range(randomizer.randrange(4))]
            lines.append(f"{target}: {arith()}")
            label += 1
    data = {DATA_BASE + 4 * i: randomizer.getrandbits(32) for i in range(0x100)}
    return "\n".join(lines), data


@cocotb.test()
async def random_programs(dut: DUT) -> None:
    randomizer = random.Random(0x2007 + BIG_ENDIAN)
    for _ in range(12):
        program, data = random_program(randomizer, 300)
        await check_program(dut, program, data)
