from __future__ import annotations

from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, RisingEdge
from serial_line import receive_frame, send_frame

if TYPE_CHECKING:
    from stubs.mips_uart import MipsUart as DUT
else:
    DUT = Any

CYCLES_PER_BIT = 8
FRAME_CYCLES = 10 * CYCLES_PER_BIT


async def start(dut: DUT) -> None:
    Clock(dut.clk, 10, unit="ns").start(start_high=False)
    dut.reset.value = 1
    dut.transmit_data.value = 0
    dut.transmit_start.value = 0
    dut.receive_acknowledge.value = 0
    dut.uart_receive.value = 1
    await ClockCycles(dut.clk, 3)
    dut.reset.value = 0
    await RisingEdge(dut.clk)


async def transmit(dut: DUT, value: int) -> None:
    while int(dut.transmit_ready.value) == 0:
        await RisingEdge(dut.clk)
    dut.transmit_data.value = value
    dut.transmit_start.value = 1
    await RisingEdge(dut.clk)
    dut.transmit_start.value = 0


async def acknowledge(dut: DUT) -> None:
    dut.receive_acknowledge.value = 1
    await RisingEdge(dut.clk)
    dut.receive_acknowledge.value = 0
    await RisingEdge(dut.clk)


@cocotb.test()
async def transmits_frames_back_to_back(dut: DUT) -> None:
    await start(dut)
    values = [0x55, 0x00, 0xFF, 0xA3]

    async def send_all() -> None:
        for value in values:
            await transmit(dut, value)
            await ClockCycles(dut.clk, 2)
            assert int(dut.transmit_ready.value) == 0, "ready while sending"
            dut.transmit_data.value = 0x99
            dut.transmit_start.value = 1
            await RisingEdge(dut.clk)
            dut.transmit_start.value = 0

    sender = cocotb.start_soon(send_all())
    received = [await receive_frame(dut.clk, dut.uart_transmit, CYCLES_PER_BIT, 3 * FRAME_CYCLES) for _ in values]
    await sender
    assert received == values, [hex(value) for value in received]
    await ClockCycles(dut.clk, 2 * FRAME_CYCLES)
    assert int(dut.uart_transmit.value) == 1
    assert int(dut.transmit_ready.value) == 1


@cocotb.test()
async def receives_frames(dut: DUT) -> None:
    await start(dut)
    for value in (0x00, 0xFF, 0x5A, 0x81):
        await send_frame(dut.clk, dut.uart_receive, value, CYCLES_PER_BIT)
        await ClockCycles(dut.clk, 2)
        assert int(dut.receive_valid.value) == 1, f"{value:#04x} not received"
        assert int(dut.receive_data.value) == value, hex(int(dut.receive_data.value))
        await acknowledge(dut)
        assert int(dut.receive_valid.value) == 0, "acknowledge did not clear valid"


@cocotb.test()
async def newer_byte_replaces_unread_one(dut: DUT) -> None:
    await start(dut)
    await send_frame(dut.clk, dut.uart_receive, 0x11, CYCLES_PER_BIT)
    await send_frame(dut.clk, dut.uart_receive, 0x22, CYCLES_PER_BIT)
    await ClockCycles(dut.clk, 2)
    assert int(dut.receive_valid.value) == 1
    assert int(dut.receive_data.value) == 0x22


@cocotb.test()
async def ignores_glitches_and_framing_errors(dut: DUT) -> None:
    await start(dut)
    dut.uart_receive.value = 0
    await ClockCycles(dut.clk, 2)
    dut.uart_receive.value = 1
    await ClockCycles(dut.clk, 3 * CYCLES_PER_BIT)
    assert int(dut.receive_valid.value) == 0, "glitch taken as a start bit"

    await send_frame(dut.clk, dut.uart_receive, 0x3C, CYCLES_PER_BIT, stop_bit=0)
    await ClockCycles(dut.clk, 2 * CYCLES_PER_BIT)
    assert int(dut.receive_valid.value) == 0, "frame without a stop bit accepted"

    await send_frame(dut.clk, dut.uart_receive, 0xC3, CYCLES_PER_BIT)
    await ClockCycles(dut.clk, 2)
    assert int(dut.receive_valid.value) == 1
    assert int(dut.receive_data.value) == 0xC3


@cocotb.test()
async def received_byte_holds_while_next_arrives(dut: DUT) -> None:
    await start(dut)
    await send_frame(dut.clk, dut.uart_receive, 0x0F, CYCLES_PER_BIT)
    await ClockCycles(dut.clk, 2)
    next_frame = cocotb.start_soon(send_frame(dut.clk, dut.uart_receive, 0xF0, CYCLES_PER_BIT))
    for _ in range(9 * CYCLES_PER_BIT):
        await RisingEdge(dut.clk)
        assert int(dut.receive_data.value) == 0x0F, "received byte changed mid-frame"
    await next_frame


@cocotb.test()
async def break_condition_is_not_a_byte(dut: DUT) -> None:
    await start(dut)
    dut.uart_receive.value = 0
    await ClockCycles(dut.clk, 15 * CYCLES_PER_BIT)
    dut.uart_receive.value = 1
    await ClockCycles(dut.clk, 12 * CYCLES_PER_BIT)
    assert int(dut.receive_valid.value) == 0, "break taken as a byte"
