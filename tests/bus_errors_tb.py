from __future__ import annotations

from typing import TYPE_CHECKING, Any

import cocotb
from serial_line import receive_frame
from soc_tb import CYCLES_PER_BIT, start

if TYPE_CHECKING:
    from stubs.mips_soc import MipsSoc as DUT
else:
    DUT = Any

INSTRUCTION_BUS_ERROR = 6 << 2
DATA_BUS_ERROR = 7 << 2
EXPECTED_REPLIES = [
    0x5A,
    *[DATA_BUS_ERROR] * 6,
    0x5A,
    0x00,
    DATA_BUS_ERROR,
    0x00,
    INSTRUCTION_BUS_ERROR,
    INSTRUCTION_BUS_ERROR,
    0x21,
]


@cocotb.test()
async def unmapped_physical_addresses_raise_bus_errors(dut: DUT) -> None:
    await start(dut)
    replies = [
        await receive_frame(dut.clk, dut.uart_transmit, CYCLES_PER_BIT, 40 * CYCLES_PER_BIT) for _ in EXPECTED_REPLIES
    ]
    assert replies == EXPECTED_REPLIES, [hex(value) for value in replies]
