from __future__ import annotations

import random
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, RisingEdge
from mips_iss import multiply_divide
from pkg_consts import read_constants

if TYPE_CHECKING:
    from stubs.mips_muldiv import MipsMuldiv as DUT
else:
    DUT = Any

MULDIV = read_constants("MULDIV", "muldiv_operation_t")
MNEMONICS = {"mult": "MULT", "multu": "MULTU", "div": "DIV", "divu": "DIVU"}
EDGE_VALUES = [0, 1, 2, 3, 0x7FFF_FFFF, 0x8000_0000, 0x8000_0001, 0xFFFF_FFFF, 0xFFFF_FFFE, 0x1234_5678]
BUSY_CYCLES = 33


async def reset(dut: DUT) -> None:
    Clock(dut.clk, 10, unit="ns").start(start_high=False)
    dut.reset.value = 1
    dut.start.value = 0
    dut.muldiv_operation.value = MULDIV["NONE"]
    dut.rs_value.value = 0
    dut.rt_value.value = 0
    await ClockCycles(dut.clk, 2)
    await FallingEdge(dut.clk)
    dut.reset.value = 0


async def issue(dut: DUT, operation: str, rs_value: int, rt_value: int = 0) -> None:
    dut.start.value = 1
    dut.muldiv_operation.value = MULDIV[operation]
    dut.rs_value.value = rs_value
    dut.rt_value.value = rt_value
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.start.value = 0
    dut.muldiv_operation.value = MULDIV["NONE"]
    dut.rs_value.value = 0
    dut.rt_value.value = 0


async def check(dut: DUT, mnemonic: str, rs_value: int, rt_value: int) -> None:
    await issue(dut, MNEMONICS[mnemonic], rs_value, rt_value)
    busy_cycles = 0
    while int(dut.busy.value):
        busy_cycles += 1
        await FallingEdge(dut.clk)
    expected_hi, expected_lo = multiply_divide(mnemonic, rs_value, rt_value)
    where = f"{mnemonic} {rs_value:#010x}, {rt_value:#010x}"
    assert busy_cycles == BUSY_CYCLES, f"{where}: busy for {busy_cycles} cycles"
    hi, lo = dut.hi.value.to_unsigned(), dut.lo.value.to_unsigned()
    assert (hi, lo) == (expected_hi, expected_lo), (
        f"{where}: hi/lo {hi:#010x}/{lo:#010x}, expected {expected_hi:#010x}/{expected_lo:#010x}"
    )


@cocotb.test()
async def model_sanity(dut: DUT) -> None:
    assert multiply_divide("mult", 0xFFFF_FFFF, 2) == (0xFFFF_FFFF, 0xFFFF_FFFE)
    assert multiply_divide("multu", 0xFFFF_FFFF, 2) == (1, 0xFFFF_FFFE)
    assert multiply_divide("div", (-7) & 0xFFFF_FFFF, 2) == ((-1) & 0xFFFF_FFFF, (-3) & 0xFFFF_FFFF)
    assert multiply_divide("div", 7, (-2) & 0xFFFF_FFFF) == (1, (-3) & 0xFFFF_FFFF)
    assert multiply_divide("div", 0x8000_0000, 0xFFFF_FFFF) == (0, 0x8000_0000)
    assert multiply_divide("divu", 7, 0) == (7, 0xFFFF_FFFF)
    await reset(dut)
    await check(dut, "mult", 6, 7)


@cocotb.test()
async def move_to_hi_and_lo(dut: DUT) -> None:
    await reset(dut)
    await issue(dut, "MTHI", 0xDEAD_BEEF)
    await issue(dut, "MTLO", 0x0BAD_F00D)
    assert int(dut.busy.value) == 0
    assert dut.hi.value.to_unsigned() == 0xDEAD_BEEF
    assert dut.lo.value.to_unsigned() == 0x0BAD_F00D


@cocotb.test()
async def edge_operands(dut: DUT) -> None:
    await reset(dut)
    for mnemonic in MNEMONICS:
        for rs_value in EDGE_VALUES:
            for rt_value in EDGE_VALUES:
                await check(dut, mnemonic, rs_value, rt_value)


@cocotb.test()
async def random_operands(dut: DUT) -> None:
    await reset(dut)
    randomizer = random.Random(0x2008)
    for _ in range(400):
        await check(dut, randomizer.choice(list(MNEMONICS)), randomizer.getrandbits(32), randomizer.getrandbits(randomizer.choice([4, 16, 32])))
