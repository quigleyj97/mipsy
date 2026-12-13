from __future__ import annotations

import random
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.triggers import Timer

if TYPE_CHECKING:
    from stubs.mips_tlb import MipsTlb as DUT
else:
    DUT = Any

Entries = dict[int, tuple[int, int]]


async def write(dut: DUT, entries: Entries, index: int, high: int, low: int) -> None:
    dut.tlb_write_index.value = index
    dut.tlb_index.value = index
    dut.entry_high.value = high
    dut.entry_low.value = low
    dut.tlb_write_enable.value = 1
    await Timer(1, unit="ns")
    dut.clk.value = 1
    await Timer(1, unit="ns")
    dut.clk.value = 0
    dut.tlb_write_enable.value = 0
    entries[index] = (high & 0xFFFF_FFC0, low & 0xFFFF_FF00)
    assert (int(dut.tlb_read_entry_high.value), int(dut.tlb_read_entry_low.value)) == entries[index], index


async def initialize(dut: DUT) -> Entries:
    # The TLB has no reset port. Give every slot a distinct VPN before lookups.
    dut.clk.value = 0
    dut.tlb_shutdown.value = 0
    dut.instruction_lookup_page.value = 0
    dut.data_lookup_page.value = 0
    entries: Entries = {}
    for index in range(64):
        await write(dut, entries, index, ((0x100 + index) << 12) | (index << 6), (index << 12) | 0x600)
    return entries


async def lookup(
    dut: DUT, entries: Entries, pid: int, probe: int, instruction: int, data: int, shutdown: bool = False
) -> None:
    dut.entry_high.value = (probe << 12) | (pid << 6)
    dut.instruction_lookup_page.value = instruction
    dut.data_lookup_page.value = data
    dut.tlb_shutdown.value = int(shutdown)
    await Timer(1, unit="ns")

    # A tag can match even when V is clear. The core checks V and D separately.
    for port, page, hit, multiple, result in (
        ("probe", probe, dut.probe_hit, dut.probe_multiple_match, dut.probe_index),
        ("instruction", instruction, dut.instruction_lookup_hit,
         dut.instruction_lookup_multiple_match, dut.instruction_lookup_entry_low),
        ("data", data, dut.data_lookup_hit, dut.data_lookup_multiple_match, dut.data_lookup_entry_low),
    ):
        matches = [
            i for i, (high, low) in entries.items()
            if high >> 12 == page and (low & 0x100 or (high >> 6) & 63 == pid)
        ]
        where = f"{port}, VPN {page:#x}, PID {pid}, matches {matches}, shutdown {shutdown}"
        assert int(multiple.value) == (len(matches) > 1), where
        expected_hit = len(matches) == 1 and not shutdown
        assert int(hit.value) == expected_hit, where
        if expected_hit:
            index = matches[0]
            assert int(result.value) == (index if port == "probe" else entries[index][1]), where


@cocotb.test()
async def process_and_global_matches(dut: DUT) -> None:
    entries = await initialize(dut)
    for pid in range(64):
        for index in range(64):
            await lookup(dut, entries, pid, 0x100 + index, 0x100 + pid, 0x13F - index)
    await write(dut, entries, 7, 0xABCD_EFFF, 0x1234_51FF)
    for pid in range(64):
        await lookup(dut, entries, pid, 0xABCDE, 0xABCDE, 0xABCDE)
    await lookup(dut, entries, 2, 0x102, 0xABCDE, 0x102, shutdown=True)


@cocotb.test()
async def simultaneous_ports_and_duplicates(dut: DUT) -> None:
    entries = await initialize(dut)
    await write(dut, entries, 63, 0x101000 | (2 << 6), 0x1234_5600)
    await lookup(dut, entries, 2, 0x101, 0x102, 0x101)
    await write(dut, entries, 32, 0x101000, 0x4567_8700)
    for pid in (1, 2, 3):
        await lookup(dut, entries, pid, 0x101, 0x101, 0x101)
        await lookup(dut, entries, pid, 0x101, 0x100 + pid, 0xFFFFF)
    await write(dut, entries, 32, 0x4567_8000, 0xDEAD_B700)
    await lookup(dut, entries, 2, 0x101, 0x102, 0x45678)


@cocotb.test()
async def randomized_replacement(dut: DUT) -> None:
    entries = await initialize(dut)
    rng = random.Random(0x2009)
    for _ in range(1000):
        index = rng.randrange(64)
        high = rng.randrange(32) << 12 | rng.getrandbits(12)
        await write(dut, entries, index, high, rng.getrandbits(32))
        other = rng.randrange(64)
        dut.tlb_index.value = other
        await lookup(dut, entries, rng.randrange(64), rng.randrange(32), high >> 12, rng.randrange(32))
        assert (int(dut.tlb_read_entry_high.value), int(dut.tlb_read_entry_low.value)) == entries[other], other
