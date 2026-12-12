from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge
from serial_line import receive_frame, send_frame

if TYPE_CHECKING:
    from stubs.mips_soc import MipsSoc as DUT
else:
    DUT = Any

BIG_ENDIAN = os.environ["MIPSY_BIG_ENDIAN"] == "1"
CYCLES_PER_BIT = 8


async def start(dut: DUT) -> None:
    Clock(dut.clk, 10, unit="ns").start(start_high=False)
    dut.reset.value = 1
    dut.buttons.value = 0
    dut.uart_receive.value = 1
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    dut.reset.value = 0


async def led_values(dut: DUT, cycles: int) -> list[int]:
    seen = [dut.leds.value.to_unsigned()]
    for _ in range(cycles):
        await FallingEdge(dut.clk)
        value = dut.leds.value.to_unsigned()
        if value != seen[-1]:
            seen.append(value)
    return seen


@cocotb.test()
async def firmware_drives_leds(dut: DUT) -> None:
    await start(dut)
    seen = await led_values(dut, 60)
    last_byte = 0x78 if BIG_ENDIAN else 0x12
    assert seen == [0x00, 0xA5, 0xB7, last_byte, 0x00], [hex(value) for value in seen]

    for pattern in (0x55, 0x2A, 0x7F, 0x00):
        dut.buttons.value = pattern
        await ClockCycles(dut.clk, 20)
        assert dut.leds.value.to_unsigned() == pattern, f"buttons {pattern:#04x}"


@cocotb.test()
async def firmware_echoes_serial_bytes(dut: DUT) -> None:
    await start(dut)
    await ClockCycles(dut.clk, 60)
    for value in (0x4D, 0x00, 0xFF, 0x0A):
        await send_frame(dut.clk, dut.uart_receive, value, CYCLES_PER_BIT)
        echoed = await receive_frame(dut.clk, dut.uart_transmit, CYCLES_PER_BIT, 40 * CYCLES_PER_BIT)
        assert echoed == value, f"sent {value:#04x}, echoed {echoed:#04x}"
