from __future__ import annotations

from typing import TYPE_CHECKING, Any

import cocotb
from serial_line import receive_frame, send_frame
from soc_tb import CYCLES_PER_BIT, start

if TYPE_CHECKING:
    from stubs.mips_soc import MipsSoc as DUT
else:
    DUT = Any


@cocotb.test()
async def only_reads_acknowledge_received_bytes(dut: DUT) -> None:
    await start(dut)
    await send_frame(dut.clk, dut.uart_receive, 0x41, CYCLES_PER_BIT)
    replies = [await receive_frame(dut.clk, dut.uart_transmit, CYCLES_PER_BIT, 40 * CYCLES_PER_BIT) for _ in range(4)]
    assert replies == [0x2A, 0x02, 0x41, 0x00], [hex(value) for value in replies]
