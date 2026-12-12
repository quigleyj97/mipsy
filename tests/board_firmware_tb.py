from __future__ import annotations

from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.triggers import ClockCycles
from serial_line import receive_frame, send_frame
from soc_tb import CYCLES_PER_BIT, start

if TYPE_CHECKING:
    from stubs.mips_soc import MipsSoc as DUT
else:
    DUT = Any

GREETING = b"mipsy\r\n"


@cocotb.test()
async def greets_then_echoes(dut: DUT) -> None:
    await start(dut)
    greeting = bytes([await receive_frame(dut.clk, dut.uart_transmit, CYCLES_PER_BIT, 400) for _ in GREETING])
    assert greeting == GREETING, greeting
    await ClockCycles(dut.clk, 20)
    for value in b"ok":
        await send_frame(dut.clk, dut.uart_receive, value, CYCLES_PER_BIT)
        echoed = await receive_frame(dut.clk, dut.uart_transmit, CYCLES_PER_BIT, 40 * CYCLES_PER_BIT)
        assert echoed == value, f"sent {value:#04x}, echoed {echoed:#04x}"
