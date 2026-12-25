from __future__ import annotations

import os
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.triggers import Timer
from mips_iss import TLB_REGISTERS, Profile
from pkg_consts import read_constants

if TYPE_CHECKING:
    from stubs.mips_cop0 import MipsCop0 as DUT
else:
    DUT = Any

OP = read_constants("COP0", "cop0_operation_t")
INDEX, RANDOM, ENTRYLO, CONTEXT, BADVA, ENTRYHI, STATUS, CAUSE, EPC, PRID = 0, 1, 2, 4, 8, 10, 12, 13, 14, 15
TARGET_ADDRESS = 6
BREAKPOINT_PROGRAM_COUNTER, BREAKPOINT_DATA_ADDRESS, DEBUG_CONTROL = 3, 5, 7
BREAKPOINT_DATA_ADDRESS_MASK, BREAKPOINT_PROGRAM_COUNTER_MASK = 9, 11
DEBUG_ENABLE, PROGRAM_COUNTER_ENABLE, DATA_ADDRESS_ENABLE = 1 << 23, 1 << 24, 1 << 25
DATA_READ_ENABLE, DATA_WRITE_ENABLE, KERNEL_ENABLE, USER_ENABLE, TRAP_ENABLE = 1 << 26, 1 << 27, 1 << 29, 1 << 30, 1 << 31
ANY_BREAK, PROGRAM_COUNTER_BREAK, DATA_ADDRESS_BREAK, DATA_READ_BREAK, DATA_WRITE_BREAK = 1, 2, 4, 8, 16
BEV = 1 << 22
HAS_TLB = Profile(os.environ.get("MIPSY_PROFILE", Profile.R2000.value)) is Profile.R2000
PROCESSOR_ID = 0x100 if HAS_TLB else 0x2
HAS_BRANCH_TARGET = not HAS_TLB
HAS_DEBUG_REGISTERS = not HAS_TLB


async def tick(dut: DUT) -> None:
    await Timer(1, unit="ns")
    dut.clk.value = 1
    await Timer(1, unit="ns")
    dut.clk.value = 0


async def reset(dut: DUT) -> None:
    dut.clk.value = 0
    dut.operation_enable.value = 0
    dut.cop0_operation.value = OP["NONE"]
    dut.register_address.value = 0
    dut.write_data.value = 0
    dut.exception_taken.value = 0
    dut.exception_code.value = 0
    dut.exception_in_delay_slot.value = 0
    dut.exception_branch_taken.value = 0
    dut.exception_branch_target.value = 0
    dut.exception_coprocessor.value = 0
    dut.exception_program_counter.value = 0
    dut.exception_tlb_multiple_match.value = 0
    dut.bad_virtual_address_valid.value = 0
    dut.bad_virtual_address.value = 0
    dut.breakpoint_instruction_address.value = 0
    dut.breakpoint_data_address.value = 0
    dut.breakpoint_data_read.value = 0
    dut.breakpoint_data_write.value = 0
    dut.breakpoint_record.value = 0
    dut.hardware_interrupts.value = 0
    dut.isolated_load.value = 0
    dut.tlb_read_entry_high.value = 0
    dut.tlb_read_entry_low.value = 0
    dut.probe_hit.value = 0
    dut.probe_multiple_match.value = 0
    dut.probe_index.value = 0
    dut.reset.value = 1
    await tick(dut)
    dut.reset.value = 0


async def issue(dut: DUT, operation: str, register: int = 0, value: int = 0) -> None:
    dut.register_address.value = register
    dut.write_data.value = value
    dut.cop0_operation.value = OP[operation]
    dut.operation_enable.value = 1
    await tick(dut)
    dut.operation_enable.value = 0
    dut.cop0_operation.value = OP["NONE"]


async def check(dut: DUT, register: int, expected: int) -> None:
    dut.register_address.value = register
    await Timer(1, unit="ns")
    got = dut.read_data.value.to_unsigned()
    assert got == expected, f"CP0 ${register} got {got:#010x}, expected {expected:#010x}"


@cocotb.test()
async def reset_and_write_masks(dut: DUT) -> None:
    await reset(dut)
    for reg in range(32):
        await check(dut, reg, {RANDOM: 63 << 8 if HAS_TLB else 0, STATUS: BEV, PRID: PROCESSOR_ID}.get(reg, 0))
    await issue(dut, "MTC0", RANDOM, 0)
    await check(dut, RANDOM, 62 << 8 if HAS_TLB else 0)
    for reg, expected in (
        (INDEX, 0x3F00), (ENTRYLO, 0xFFFF_FF00), (CONTEXT, 0xFFE0_0000),
        (BADVA, 0), (ENTRYHI, 0xFFFF_FFC0), (STATUS, 0xF04F_FF3F),
        (CAUSE, 0x300), (EPC, 0xFFFF_FFFF), (PRID, PROCESSOR_ID),
        (BREAKPOINT_PROGRAM_COUNTER, 0xFFFF_FFFF if HAS_DEBUG_REGISTERS else 0),
        (BREAKPOINT_DATA_ADDRESS, 0xFFFF_FFFF if HAS_DEBUG_REGISTERS else 0),
        (DEBUG_CONTROL, 0xFF80_303F if HAS_DEBUG_REGISTERS else 0),
        (BREAKPOINT_DATA_ADDRESS_MASK, 0xFFFF_FFFF if HAS_DEBUG_REGISTERS else 0),
        (BREAKPOINT_PROGRAM_COUNTER_MASK, 0xFFFF_FFFF if HAS_DEBUG_REGISTERS else 0),
        (TARGET_ADDRESS, 0),
    ):
        await issue(dut, "MTC0", reg, 0xFFFF_FFFF)
        await check(dut, reg, expected if HAS_TLB or reg not in TLB_REGISTERS else 0)
    assert int(dut.cache_isolated.value) == 1
    assert int(dut.cop0_usable.value) == 1
    dut.cop0_operation.value = OP["MTC0"]
    dut.register_address.value = EPC
    dut.write_data.value = 0
    await tick(dut)
    await check(dut, EPC, 0xFFFF_FFFF)


@cocotb.test()
async def exception_stack_and_rfe(dut: DUT) -> None:
    await reset(dut)
    for stack in range(64):
        await issue(dut, "MTC0", STATUS, BEV | stack)
        assert int(dut.kernel_mode.value) == int(not stack & 2)
        assert int(dut.cop0_usable.value) == int(not stack & 2)
        dut.exception_taken.value = 1
        await tick(dut)
        dut.exception_taken.value = 0
        await check(dut, STATUS, BEV | ((stack & 15) << 2))
        assert int(dut.kernel_mode.value) == 1
        await issue(dut, "RFE")
        # RFE keeps the oldest pair and copies it to the previous pair.
        await check(dut, STATUS, BEV | (stack & 15) | ((stack & 12) << 2))


@cocotb.test()
async def nested_exceptions_and_priority(dut: DUT) -> None:
    await reset(dut)
    await issue(dut, "MTC0", STATUS, 0x07)
    await issue(dut, "MTC0", CAUSE, 0x200)
    await issue(dut, "MTC0", ENTRYHI, 0xC0)
    dut.exception_taken.value = 1
    dut.exception_code.value = 2
    dut.exception_in_delay_slot.value = 1
    dut.exception_program_counter.value = 0x8000_1030
    dut.bad_virtual_address_valid.value = 1
    dut.bad_virtual_address.value = 0x1234_5678
    await issue(dut, "MTC0", STATUS, 0xFFFF_FFFF)
    await check(dut, STATUS, 0x1C)
    await check(dut, CAUSE, 0x8000_0208)
    await check(dut, EPC, 0x8000_1030)
    await check(dut, ENTRYHI, 0x1234_50C0 if HAS_TLB else 0)
    await check(dut, CONTEXT, 0x12345 << 2 if HAS_TLB else 0)

    dut.exception_code.value = 11
    dut.exception_coprocessor.value = 3
    dut.exception_in_delay_slot.value = 0
    dut.exception_program_counter.value = 0x8000_0090
    dut.bad_virtual_address_valid.value = 0
    dut.bad_virtual_address.value = 0
    await issue(dut, "MTC0", EPC, 0)
    dut.exception_taken.value = 0
    await check(dut, EPC, 0x8000_0090)
    await check(dut, STATUS, 0x30)
    await check(dut, BADVA, 0x1234_5678)
    await check(dut, CAUSE, 0x3000_022C)
    await issue(dut, "MTC0", CAUSE, 0x100)
    await check(dut, CAUSE, 0x3000_012C)
    await issue(dut, "RFE")
    await check(dut, STATUS, 0x3C)
    await issue(dut, "RFE")
    await check(dut, STATUS, 0x3F)


@cocotb.test()
async def branch_taken_and_target(dut: DUT) -> None:
    await reset(dut)
    first_target = 0x8000_2000 if HAS_BRANCH_TARGET else 0
    for in_delay_slot, taken, target, cause, target_address in (
        (1, 1, 0x8000_2000, 0xC000_0000 if HAS_BRANCH_TARGET else 0x8000_0000, first_target),
        (1, 0, 0x8000_3000, 0x8000_0000, first_target),
        (0, 1, 0x8000_4000, 0, first_target),
    ):
        dut.exception_in_delay_slot.value = in_delay_slot
        dut.exception_branch_taken.value = taken
        dut.exception_branch_target.value = target
        dut.exception_taken.value = 1
        await tick(dut)
        dut.exception_taken.value = 0
        await check(dut, CAUSE, cause)
        await check(dut, TARGET_ADDRESS, target_address)
    await issue(dut, "MTC0", TARGET_ADDRESS, 0x1234_5678)
    await check(dut, TARGET_ADDRESS, first_target)


async def check_traps(dut: DUT, instruction: int, data: int) -> None:
    await Timer(1, unit="ns")
    got = int(dut.instruction_breakpoint_trap.value), int(dut.data_breakpoint_trap.value)
    assert got == (instruction, data), f"breakpoint traps got {got}, expected {(instruction, data)}"


@cocotb.test(skip=not HAS_DEBUG_REGISTERS)
async def breakpoints(dut: DUT) -> None:
    await reset(dut)
    await issue(dut, "MTC0", BREAKPOINT_PROGRAM_COUNTER, 0x8000_1000)
    await issue(dut, "MTC0", BREAKPOINT_PROGRAM_COUNTER_MASK, 0xFFFF_FFF0)
    await issue(dut, "MTC0", BREAKPOINT_DATA_ADDRESS, 0x0000_4000)
    await issue(dut, "MTC0", BREAKPOINT_DATA_ADDRESS_MASK, 0xFFFF_FF00)
    dut.breakpoint_instruction_address.value = 0x8000_100C
    dut.breakpoint_data_address.value = 0x0000_40FF
    dut.breakpoint_data_read.value = 1
    await check_traps(dut, 0, 0)

    everything = (DEBUG_ENABLE | PROGRAM_COUNTER_ENABLE | DATA_ADDRESS_ENABLE | DATA_READ_ENABLE
                  | DATA_WRITE_ENABLE | KERNEL_ENABLE | TRAP_ENABLE)
    await issue(dut, "MTC0", DEBUG_CONTROL, everything)
    await check_traps(dut, 1, 1)
    for disabled in (DEBUG_ENABLE, KERNEL_ENABLE):
        await issue(dut, "MTC0", DEBUG_CONTROL, everything & ~disabled)
        await check_traps(dut, 0, 0)
    for disabled, traps in ((PROGRAM_COUNTER_ENABLE, (0, 1)), (DATA_ADDRESS_ENABLE, (1, 0)),
                            (DATA_READ_ENABLE, (1, 0)), (TRAP_ENABLE, (0, 0))):
        await issue(dut, "MTC0", DEBUG_CONTROL, everything & ~disabled)
        await check_traps(dut, *traps)

    await issue(dut, "MTC0", DEBUG_CONTROL, everything)
    await issue(dut, "MTC0", STATUS, BEV | 2)
    await check_traps(dut, 0, 0)
    await issue(dut, "MTC0", DEBUG_CONTROL, everything | USER_ENABLE)
    await check_traps(dut, 1, 1)
    await issue(dut, "MTC0", STATUS, BEV)

    dut.breakpoint_instruction_address.value = 0x8000_1010
    dut.breakpoint_data_address.value = 0x0000_4100
    await check_traps(dut, 0, 0)
    dut.breakpoint_data_address.value = 0x0000_4000
    dut.breakpoint_data_read.value = 0
    await check_traps(dut, 0, 0)
    dut.breakpoint_data_write.value = 1
    await check_traps(dut, 0, 1)
    await issue(dut, "MTC0", DEBUG_CONTROL, everything & ~DATA_WRITE_ENABLE)
    await check_traps(dut, 0, 0)

    record_only = everything & ~TRAP_ENABLE
    await issue(dut, "MTC0", DEBUG_CONTROL, record_only)
    await tick(dut)
    await check(dut, DEBUG_CONTROL, record_only)
    dut.breakpoint_record.value = 1
    await tick(dut)
    await check(dut, DEBUG_CONTROL, record_only | ANY_BREAK | DATA_ADDRESS_BREAK | DATA_WRITE_BREAK)
    dut.breakpoint_instruction_address.value = 0x8000_1000
    dut.breakpoint_data_write.value = 0
    dut.breakpoint_data_read.value = 1
    await tick(dut)
    dut.breakpoint_record.value = 0
    await check(dut, DEBUG_CONTROL, record_only | 0x1F)
    await issue(dut, "MTC0", DEBUG_CONTROL, everything)
    await check_traps(dut, 1, 1)
    dut.breakpoint_record.value = 1
    await tick(dut)
    dut.breakpoint_record.value = 0
    await check(dut, DEBUG_CONTROL, everything | ANY_BREAK | PROGRAM_COUNTER_BREAK)
    await issue(dut, "MTC0", DEBUG_CONTROL, 0)
    await check(dut, DEBUG_CONTROL, 0)


@cocotb.test()
async def pending_and_masked_interrupts(dut: DUT) -> None:
    await reset(dut)
    for pending in range(256):
        dut.hardware_interrupts.value = pending >> 2
        await issue(dut, "MTC0", CAUSE, (pending & 3) << 8)
        await check(dut, CAUSE, pending << 8)
        for mask in (0xFF, 0xFF ^ pending, *(1 << bit for bit in range(8))):
            await issue(dut, "MTC0", STATUS, (mask << 8) | 1)
            assert int(dut.interrupt_requested.value) == bool(mask & pending), (mask, pending)
        await issue(dut, "MTC0", STATUS, 0xFF00)
        assert int(dut.interrupt_requested.value) == 0


@cocotb.test(skip=not HAS_TLB)
async def tlb_operations(dut: DUT) -> None:
    await reset(dut)
    dut.cop0_operation.value = OP["TLBWR"]
    dut.operation_enable.value = 1
    for cycle in range(113):
        index = 63 - cycle % 56
        await check(dut, RANDOM, index << 8)
        assert int(dut.tlb_write_enable.value) == 1
        assert int(dut.tlb_write_index.value) == index
        await tick(dut)
    dut.operation_enable.value = 0
    await Timer(1, unit="ns")
    assert int(dut.tlb_write_enable.value) == 0
    await issue(dut, "MTC0", INDEX, 5 << 8)
    dut.cop0_operation.value = OP["TLBWI"]
    dut.operation_enable.value = 1
    await Timer(1, unit="ns")
    assert int(dut.tlb_write_enable.value) == 1
    assert int(dut.tlb_write_index.value) == 5
    dut.tlb_read_entry_high.value = 0xDEAD_B040
    dut.tlb_read_entry_low.value = 0x1234_5700
    await issue(dut, "TLBR")
    await check(dut, ENTRYHI, 0xDEAD_B040)
    await check(dut, ENTRYLO, 0x1234_5700)
    await issue(dut, "TLBP")
    await check(dut, INDEX, 0x8000_0500)
    dut.probe_hit.value = 1
    dut.probe_index.value = 42
    await issue(dut, "TLBP")
    await check(dut, INDEX, 42 << 8)
    dut.probe_hit.value = 0
    dut.probe_multiple_match.value = 1
    await issue(dut, "TLBP")
    await issue(dut, "MTC0", STATUS, 0)
    await check(dut, STATUS, 1 << 21)
    assert int(dut.tlb_shutdown.value) == 1
    await reset(dut)
    assert int(dut.tlb_shutdown.value) == 0
