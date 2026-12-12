from __future__ import annotations

import random
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import FallingEdge, RisingEdge, Timer

if TYPE_CHECKING:
    from stubs.mips_regfile import MipsRegfile as DUT
else:
    DUT = Any


class Model:
    def __init__(self) -> None:
        self.regs = [0] * 32

    def read(self, addr: int, we: bool, waddr: int, wdata: int) -> int:
        if addr == 0:
            return 0
        if we and waddr == addr:
            return wdata
        return self.regs[addr]

    def clock(self, we: bool, waddr: int, wdata: int) -> None:
        if we and waddr != 0:
            self.regs[waddr] = wdata


async def start(dut: DUT) -> Model:
    Clock(dut.clk, 10, unit="ns").start(start_high=False)
    dut.write_enable.value = 0
    dut.write_addr.value = 0
    dut.write_data.value = 0
    dut.read_addr_a.value = 0
    dut.read_addr_b.value = 0
    await FallingEdge(dut.clk)
    model = Model()
    for r in range(1, 32):
        await cycle(dut, model, 0, 0, True, r, 0)
    return model


async def cycle(
    dut: DUT, model: Model, ra: int, rb: int, we: bool = False, waddr: int = 0, wdata: int = 0
) -> None:
    dut.read_addr_a.value = ra
    dut.read_addr_b.value = rb
    dut.write_enable.value = int(we)
    dut.write_addr.value = waddr
    dut.write_data.value = wdata
    await Timer(1, unit="ns")

    where = f"ra={ra} rb={rb} we={int(we)} waddr={waddr} wdata={wdata:#010x}"
    for port, addr in (("a", ra), ("b", rb)):
        got = getattr(dut, f"read_data_{port}").value.to_unsigned()
        expected = model.read(addr, we, waddr, wdata)
        assert got == expected, f"{where}: port {port} read {got:#010x}, expected {expected:#010x}"

    await RisingEdge(dut.clk)
    model.clock(we, waddr, wdata)
    await FallingEdge(dut.clk)


@cocotb.test()
async def write_then_read(dut: DUT) -> None:
    model = await start(dut)
    for r in range(1, 32):
        await cycle(dut, model, 0, 0, True, r, 0x0101_0101 * r)
    for r in range(32):
        await cycle(dut, model, r, 31 - r)


@cocotb.test()
async def zero_register(dut: DUT) -> None:
    model = await start(dut)
    await cycle(dut, model, 0, 0, True, 0, 0xFFFF_FFFF)
    await cycle(dut, model, 0, 0)


@cocotb.test()
async def write_enable_gates_writes(dut: DUT) -> None:
    model = await start(dut)
    await cycle(dut, model, 0, 0, True, 5, 0x1234_5678)
    await cycle(dut, model, 5, 5, False, 5, 0xDEAD_BEEF)
    await cycle(dut, model, 5, 5)


@cocotb.test()
async def same_cycle_bypass(dut: DUT) -> None:
    model = await start(dut)
    await cycle(dut, model, 7, 0, True, 7, 0xAAAA_5555)
    await cycle(dut, model, 7, 7, True, 7, 0x5555_AAAA)
    await cycle(dut, model, 7, 8)


@cocotb.test()
async def random_against_model(dut: DUT) -> None:
    model = await start(dut)
    rng = random.Random(0x2001)
    for _ in range(2000):
        await cycle(
            dut,
            model,
            rng.getrandbits(5),
            rng.getrandbits(5),
            rng.random() < 0.6,
            rng.getrandbits(5),
            rng.getrandbits(32),
        )
