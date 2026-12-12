from __future__ import annotations

from cocotb.handle import LogicObject
from cocotb.triggers import ClockCycles, RisingEdge


async def send_frame(clk: LogicObject, line: LogicObject, value: int, cycles_per_bit: int, stop_bit: int = 1) -> None:
    bits = [0] + [value >> position & 1 for position in range(8)] + [stop_bit]
    for bit in bits:
        line.value = bit
        await ClockCycles(clk, cycles_per_bit)
    line.value = 1


async def receive_frame(clk: LogicObject, line: LogicObject, cycles_per_bit: int, timeout_cycles: int) -> int:
    for _ in range(timeout_cycles):
        await RisingEdge(clk)
        if int(line.value) == 0:
            break
    else:
        raise AssertionError(f"no start bit within {timeout_cycles} cycles")
    await ClockCycles(clk, cycles_per_bit // 2)
    assert int(line.value) == 0, "start bit did not last half a bit"
    value = 0
    for position in range(8):
        await ClockCycles(clk, cycles_per_bit)
        value |= int(line.value) << position
    await ClockCycles(clk, cycles_per_bit)
    assert int(line.value) == 1, f"stop bit missing after {value:#04x}"
    return value
