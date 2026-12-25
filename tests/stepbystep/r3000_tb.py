"""Replay SingleStepTests v1 on the pipelined PlayStation core."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import cocotb
from cocotb.clock import Clock
from cocotb.handle import Release
from cocotb.triggers import FallingEdge, RisingEdge, Timer
from mips_asm import FUNCTION_CODES, IMMEDIATE_OPCODES, i_type, r_type
from stepbystep.r3000.transcode_json import decode_test

if TYPE_CHECKING:
    from stubs.mips_core import MipsCore as DUT

VECTORS = Path(__file__).parent / "r3000" / "v1"
READ, WRITE, FETCH = 1, 2, 4
LW = [i_type(IMMEDIATE_OPCODES["lw"], 0, rt, 0) for rt in range(32)]
PROLOGUE = [
    LW[1], LW[2],
    r_type(FUNCTION_CODES["mthi"], rs=1),
    0,  # Separate HI/LO operations to avoid a decode stall.
    r_type(FUNCTION_CODES["mtlo"], rs=2),
    *LW[1:], 0, 0, 0,
]


def vectors(path: Path):
    # Use the pinned decoder directly so the submodule stays read-only.
    data = path.read_bytes()
    count = int.from_bytes(data[:4], "little")
    offset = 4
    for _ in range(count):
        size, case = decode_test(data, offset)
        offset += size
        fetch = case["cycles"][0]
        assert fetch["actions"] == FETCH and fetch["sz"] == 4
        assert fetch["addr"] == case["opcode_addr"] == case["initial"]["PC"]
        assert fetch["val"] == case["opcode"]
        yield case
    assert count and offset == len(data), f"Invalid vector file {path}"


def physical(address: int) -> int:
    return address & 0x1FFF_FFFF if address >> 29 in (4, 5) else address


def memory_access(case: dict) -> tuple[int, int, int, int]:
    """Pack Ares byte/halfword transfers into one little-endian bus request."""
    cycles = case["cycles"][1:]
    if not cycles:
        return 0, 0, 0, 0
    action = cycles[0]["actions"]
    address = cycles[0]["addr"]
    enables = word = 0
    for cycle in cycles:
        assert cycle["actions"] == action and action in (READ, WRITE)
        assert cycle["addr"] >> 2 == address >> 2
        lane = cycle["addr"] & 3
        size = cycle["sz"]
        enables |= ((1 << size) - 1) << lane
        word |= (cycle["val"] & ((1 << (8 * size)) - 1)) << (8 * lane)
    # Left transfers end at the effective address. Right transfers start there.
    if case["opcode"] >> 26 in (IMMEDIATE_OPCODES["lwl"], IMMEDIATE_OPCODES["swl"]):
        address = (address & ~3) + enables.bit_length() - 1
    return action, physical(address), enables, word


async def initialize(dut: DUT, state: dict) -> None:
    dut.reset.value = 1
    dut.instruction_data.value = 0
    dut.data_read_data.value = 0
    await RisingEdge(dut.clk)
    await FallingEdge(dut.clk)
    dut.reset.value = 0
    cop0 = dut.u_cop0
    cause = state["CAUSE"]
    cop0.status_register.value = 0  # Normal exception vectors, interrupts disabled.
    cop0.exception_program_counter_register.value = state["EPC"]
    cop0.target_address_register.value = state["TAR"]
    cop0.cause_branch_delay.value = cause >> 31
    cop0.cause_branch_taken.value = (cause >> 30) & 1
    cop0.cause_coprocessor.value = (cause >> 28) & 3
    dut.hardware_interrupts.value = (cause >> 10) & 63
    cop0.software_interrupts.value = (cause >> 8) & 3
    cop0.cause_exception_code.value = (cause >> 2) & 31

    # GHDL doesn't expose the register array via VPI. Stream loads through
    # the core, returning each word three clocks after decode input.
    responses = [0, 0, 0, state["hi"], state["lo"], 0, 0, 0, *state["R"][1:]]
    for instruction, data in zip(PROLOGUE, responses, strict=True):
        dut.instruction_data.value = instruction
        dut.data_read_data.value = data
        await FallingEdge(dut.clk)

    # Issue the pending load immediately before the tested instruction.
    load = state["delay"]["load"]
    dut.instruction_data.value = LW[load["target"]] if load["target"] >= 0 else 0
    dut.pc.value = (state["PC"] - 4) & 0xFFFF_FFFF
    await Timer(1, unit="ns")


async def step(dut: DUT, case: dict) -> list[str]:
    initial, final = case["initial"], case["final"]
    errors = []

    def check(field: str, actual: int, expected: int) -> None:
        if actual != expected:
            errors.append(f"{field}={actual:#x} expected {expected:#x}")

    # Track the register file's write port through retirement. The current
    # instruction's load belongs in delay.load, separate from visible GPRs.
    registers = initial["R"].copy()
    rf = dut.u_regfile

    def writeback() -> None:
        if rf.writing.value:
            registers[int(rf.write_addr.value)] = int(rf.write_data.value)

    await initialize(dut, initial)
    check("fetch", int(dut.instruction_address.value), physical(case["opcode_addr"]))
    check("fetch_enable", int(dut.instruction_read_enable.value), 1)
    await FallingEdge(dut.clk)
    # GHDL deposits persist on bits whose underlying driver hasn't toggled.
    # Release the deposit after the edge to observe the full RTL assignment.
    dut.pc.value = Release()
    dut.instruction_data.value = case["opcode"]
    await FallingEdge(dut.clk)
    check("decode PC", int(dut.id_pc.value), initial["PC"])
    check("instruction", int(dut.id_instruction.value), case["opcode"])
    dut.instruction_data.value = 0
    branch = initial["delay"]["branch"]
    if branch["slot"]:
        dut.id_in_delay_slot.value = 1
        dut.id_delay_slot_branch_taken.value = int(branch["take"])
        dut.id_delay_slot_branch_target.value = branch["target"]
        if branch["take"]:
            dut.pc.value = branch["target"]

    dut.data_read_data.value = initial["delay"]["load"]["val"]
    for _ in range(8):
        stalled = bool(dut.id_stall.value)
        await FallingEdge(dut.clk)
        writeback()
        if not stalled:
            break
    else:
        return ["decode stalled"]

    if branch["slot"]:
        dut.id_in_delay_slot.value = Release()
        dut.id_delay_slot_branch_taken.value = Release()
        dut.id_delay_slot_branch_target.value = Release()
        dut.pc.value = Release()
        await Timer(1, unit="ns")
    # Execute. The next instruction is now in decode, including its delay flags.
    next_pc = int(dut.id_pc.value)
    branch = final["delay"]["branch"]
    check("branch.slot", int(dut.id_in_delay_slot.value), branch["slot"])
    check("branch.take", int(dut.id_delay_slot_branch_taken.value), branch["take"])
    if branch["slot"]:
        check("branch.target", int(dut.id_delay_slot_branch_target.value), branch["target"])
        if branch["take"]:
            check("redirect", int(dut.pc.value), branch["target"])

    action, address, enables, word = memory_access(case)
    read = int(dut.data_read_enable.value)
    check("read", read, action == READ)
    check("byte_enable", int(dut.data_byte_enable.value), enables if action == WRITE else 0)
    if action:
        check("address", int(dut.data_address.value), address)
    if action == WRITE:
        mask = sum(0xFF << (8 * i) for i in range(4) if enables & (1 << i))
        check("store", int(dut.data_write_data.value) & mask, word)

    exception = bool(dut.ex_exception_taken.value)
    await FallingEdge(dut.clk)
    # Memory. The preceding load is at writeback unless it retired during a stall.
    writeback()
    dut.data_read_data.value = word
    if exception:
        cop0 = dut.u_cop0
        cop0.exception_program_counter_register.value = Release()
        cop0.cause_branch_delay.value = Release()
        cop0.cause_branch_taken.value = Release()
        cop0.cause_coprocessor.value = Release()
        cop0.cause_exception_code.value = Release()
        if initial["delay"]["branch"]["take"]:
            cop0.target_address_register.value = Release()
        await Timer(1, unit="ns")
    check("PC", int(dut.pc.value) if exception else next_pc, final["PC"])
    check("EPC", int(dut.u_cop0.exception_program_counter_register.value), final["EPC"])
    check("CAUSE", int(dut.u_cop0.cause_register.value), final["CAUSE"])
    check("TAR", int(dut.u_cop0.target_address_register.value), final["TAR"])
    load = final["delay"]["load"]
    check("load.valid", int(dut.load_delay_valid.value), load["target"] > 0)
    old_register_values = {}
    if dut.load_delay_valid.value:
        check("load.register", int(dut.load_delay_register.value), load["target"])
        old_register_values[int(dut.load_delay_register.value)] = int(dut.load_delay_value.value)
    await FallingEdge(dut.clk)
    if read and rf.write_enable.value:
        check("load.target", int(rf.write_addr.value), load["target"])
        check("load.val", int(rf.write_data.value), load["val"])
    else:
        check("load.target", -1, load["target"])
        writeback()
    for register, old_value in old_register_values.items():
        registers[register] = old_value
    for i, (actual, expected) in enumerate(zip(registers, final["R"], strict=True)):
        check(f"R{i}", actual, expected)

    for _ in range(40):
        if not dut.muldiv_busy.value:
            break
        await FallingEdge(dut.clk)
    else:
        errors.append("multiply/divide timed out")
    check("hi", int(dut.hi.value), final["hi"])
    check("lo", int(dut.lo.value), final["lo"])
    return errors


@cocotb.test()
async def single_step(dut: DUT) -> None:
    dut.instruction_bus_error.value = 0
    dut.data_bus_error.value = 0
    dut.hardware_interrupts.value = 0
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start(start_high=False))
    group = os.getenv("STEPBYSTEP_GROUP")
    paths = sorted(VECTORS.glob("*.json.bin"))
    if group:
        paths = [path for path in paths if path.name == f"{group}.json.bin"]
    assert paths, f"No R3000 tests matching {group!r} in {VECTORS}"
    failed = total = 0
    with open("stepbystep-failures.txt", "w") as report:  # noqa: ASYNC230 - cocotb runs without asyncio
        for path in paths:
            count = failures = 0
            for case in vectors(path):
                count += 1
                errors = await step(dut, case)
                if errors:
                    failures += 1
                    detail = (
                        f"{case['name']} pc={case['opcode_addr']:#010x} "
                        f"opcode={case['opcode']:#010x}: {', '.join(errors)}"
                    )
                    print(detail, file=report)
                    if failures == 1:
                        dut._log.warning(detail)
            failed += failures
            total += count
            dut._log.info("%s: %d/%d passed", path.name.split(".")[0], count - failures, count)
    dut._log.info("R3000: %d/%d passed, %d failed", total - failed, total, failed)
    assert not failed, f"{failed} mismatches; see build/sim/mips_core/stepbystep-failures.txt"
