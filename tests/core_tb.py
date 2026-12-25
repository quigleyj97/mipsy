from __future__ import annotations

import copy
import os
import random
from collections.abc import Callable
from dataclasses import dataclass
from itertools import batched, product, zip_longest
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge
from core_vectors import (
    MASK,
    SENTINEL,
    arithmetic_vectors,
    hazard_programs,
    muldiv_vectors,
)
from mips_asm import assemble
from mips_iss import (
    DEBUG_ANY_BREAK,
    DEBUG_DATA_ADDRESS_BREAK,
    DEBUG_DATA_ADDRESS_ENABLE,
    DEBUG_DATA_READ_BREAK,
    DEBUG_DATA_READ_ENABLE,
    DEBUG_DATA_WRITE_BREAK,
    DEBUG_DATA_WRITE_ENABLE,
    DEBUG_ENABLE,
    DEBUG_KERNEL_ENABLE,
    DEBUG_PROGRAM_COUNTER_BREAK,
    DEBUG_PROGRAM_COUNTER_ENABLE,
    DEBUG_TRAP_ENABLE,
    Coprocessor2,
    Machine,
    Memory,
    Profile,
)

if TYPE_CHECKING:
    from stubs.mips_core import MipsCore as DUT
else:
    DUT = Any

Mappings = dict[int, tuple[int, int]]

BIG_ENDIAN = os.environ["MIPSY_BIG_ENDIAN"] == "1"
WAIT_STATES = os.environ.get("MIPSY_WAIT_STATES") == "1"
PROFILE = Profile(os.environ.get("MIPSY_PROFILE", Profile.R2000.value))
HAS_TLB = PROFILE is Profile.R2000
HAS_COP2 = PROFILE is Profile.PLAYSTATION
LOAD_DELAY = PROFILE is Profile.PLAYSTATION
FORWARDS_ISOLATED_ACCESSES = PROFILE is Profile.PLAYSTATION
CAUSE_BRANCH_TAKEN = 1 << 30 if PROFILE is Profile.PLAYSTATION else 0
CAUSE_WORD_ADDRESS_ERROR_COPROCESSOR = 3 << 28
RESET_VECTOR = 0xBFC0_0000
KERNEL_CODE_BASE = 0xBFC0_1000
DATA_BASE = 0x4000
EXCEPTION_LOG = 0x5000
DUMP_BASE = 0x7000
COP0_DUMP = 0x7080
HI_DUMP = 0x70B0
LO_DUMP = 0x70B4
HALT_ADDRESS = 0x7FFC
REFILL_COUNT = 0x7FF0
DEBUG_LOG = 0x7F00
BUS_ERROR_REGIONS = (range(0x0800_0000, 0x0C00_0000),) + (() if HAS_TLB else (range(0xFFFF_C000, 0xFFFF_D000),))
KSEG1_CODE = range(0x1FC0_0000, 0x1FC0_2000)
WIRED_MAPPINGS = {
    1: (0xFFFF_C000, 0x0800_0700),
    2: (0x0000_2000, 0x0000_2100),
    3: (0x0000_3000, 0x0000_3300),
    4: (0x0000_4000, 0x0000_4700),
    5: (0x0000_5000, 0x0000_5700),
    6: (0x0000_6000, 0x0000_6700),
    7: (0x0000_7000, 0x0000_7700),
}
PAGED_CODE_BASE = 0x0040_0C00
PAGED_CODE_MAPPINGS = {
    8: (0x0040_0000, 0x0004_3300),
    9: (0x0040_1000, 0x0004_1300),
    10: (0x0040_2000, 0x0004_2300),
}
MAX_CYCLES = 80_000 if WAIT_STATES else 20_000
RANDOM_SAMPLES = 1024 if WAIT_STATES else 224

USER_TLB_MISS_HANDLER = f"""
    lw $k0, {REFILL_COUNT}($0)
    nop
    addiu $k0, $k0, 1
    sw $k0, {REFILL_COUNT}($0)
    j general_exception
    nop
"""

DEBUG_HANDLER = f"""
    lw $k0, {DEBUG_LOG}($0)
    mfc0 $k1, $7
    addiu $k0, $k0, 4
    sw $k0, {DEBUG_LOG}($0)
    sw $k1, {DEBUG_LOG}($k0)
    mtc0 $0, $7
    j general_exception
    nop
"""

RECORD_EXCEPTION = f"""
general_exception:
    lw $k0, {EXCEPTION_LOG}($0)
    nop
    addiu $k0, $k0, 16
    sw $k0, {EXCEPTION_LOG}($0)
    mfc0 $k1, $13
    nop
    sw $k1, {EXCEPTION_LOG - 12}($k0)
    mfc0 $k1, $14
    nop
    sw $k1, {EXCEPTION_LOG - 8}($k0)
    mfc0 $k1, $8
    nop
    sw $k1, {EXCEPTION_LOG - 4}($k0)
    mfc0 $k1, $12
    nop
    sw $k1, {EXCEPTION_LOG}($k0)
"""

EXCEPTION_HANDLER = RECORD_EXCEPTION + """
    mfc0 $k1, $13
    nop
    andi $k0, $k1, 0x7c
    addiu $k1, $k0, -24
    beq $k1, $0, return_to_caller
    nop
    beq $k0, $0, resume_interrupted
    addiu $k1, $k0, -8
    beq $k1, $0, check_fetch_error
    addiu $k1, $k0, -16
    bne $k1, $0, resume_after
    nop
check_fetch_error:
    mfc0 $k0, $14
    mfc0 $k1, $8
    nop
    bne $k0, $k1, resume_after
    nop
return_to_caller:
    jr $ra
    rfe
resume_after:
    mfc0 $k0, $14
    mfc0 $k1, $13
    nop
    bltz $k1, skip_branch
    nop
    addiu $k0, $k0, 4
    jr $k0
    rfe
skip_branch:
    addiu $k0, $k0, 8
    jr $k0
    rfe
resume_interrupted:
    mtc0 $0, $13
    mfc0 $k0, $14
    nop
    jr $k0
    rfe
"""

PROLOGUE = "\n".join(f"move ${register}, $0" for register in range(1, 32)) + "\nmthi $0\nmtlo $0"
EPILOGUE = "\n".join(f"sw ${register}, {DUMP_BASE + 4 * register}($0)" for register in range(1, 32)) + "\n" + "\n".join(
    f"mfc0 $t0, ${cop0_register}\nnop\nsw $t0, {COP0_DUMP + 4 * index}($0)"
    for index, cop0_register in enumerate(
        (0, 2, 4, 8, 10, 12, 13, 14, 15) if HAS_TLB else (3, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15)
    )
) + f"""
mfhi $t0
sw $t0, {HI_DUMP}($0)
mflo $t0
sw $t0, {LO_DUMP}($0)
sw $0, {HALT_ADDRESS}($0)
halt: b halt
nop
"""


def physical_address(address: int) -> int:
    return address & 0x1FFF_FFFF if address >> 29 in (4, 5) else address


def code_physical_address(address: int, mappings: Mappings) -> int:
    for entry_high, entry_low in mappings.values() if HAS_TLB else ():
        if entry_high >> 12 == address >> 12:
            return entry_low & 0xFFFF_F000 | address & 0xFFF
    return physical_address(address)


def wired_mapping_source(mappings: Mappings) -> str:
    return "\n".join(
        f"li $t0, {index << 8}\nmtc0 $t0, $0\nli $t0, {entry_high}\nmtc0 $t0, $10\n"
        f"li $t0, {entry_low}\nmtc0 $t0, $2\ntlbwi"
        for index, (entry_high, entry_low) in mappings.items()
    )


def boot_source(code_base: int, mappings: Mappings) -> str:
    return f"""
    j boot
    nop
    .org {RESET_VECTOR + 0x100}
    {USER_TLB_MISS_HANDLER}
    .org {RESET_VECTOR + 0x140}
    {DEBUG_HANDLER}
    .org {RESET_VECTOR + 0x180}
    {EXCEPTION_HANDLER}
boot:
    {tlb_setup_source(mappings) if HAS_TLB else ""}
    lui $k0, {code_base >> 16}
    ori $k0, $k0, {code_base & 0xFFFF}
    jr $k0
    nop
    """


def tlb_setup_source(mappings: Mappings) -> str:
    return f"""
    move $t3, $0
    li $t1, 64
    lui $t2, 0xc000
clear_tlb:
    sll $t0, $t3, 8
    mtc0 $t0, $0
    sll $t0, $t3, 12
    addu $t0, $t0, $t2
    mtc0 $t0, $10
    mtc0 $0, $2
    tlbwi
    addiu $t3, $t3, 1
    bne $t3, $t1, clear_tlb
    nop
    {wired_mapping_source(mappings)}
    mtc0 $0, $0
    mtc0 $0, $2
    mtc0 $0, $10
    """


def new_memory() -> Memory:
    return Memory(
        BIG_ENDIAN,
        bus_error_regions=BUS_ERROR_REGIONS,
        isolated_cache=Memory(BIG_ENDIAN) if FORWARDS_ISOLATED_ACCESSES else None,
    )


def build_memory(
    program: str, data: dict[int, int], code_base: int = KERNEL_CODE_BASE, mappings: Mappings = WIRED_MAPPINGS
) -> Memory:
    memory = new_memory()
    memory.load_words(physical_address(RESET_VECTOR), assemble(boot_source(code_base, mappings), RESET_VECTOR))
    for offset, word in enumerate(assemble(f"{PROLOGUE}\n{program}\n{EPILOGUE}", code_base)):
        memory.load_words(code_physical_address(code_base + 4 * offset, mappings), [word])
    for address, word in data.items():
        memory.write(address, 4, word)
    return memory


InterruptSchedule = Callable[[int, Memory], int]
BusRequest = tuple[str, int, int]


def no_interrupts(cycle: int, memory: Memory) -> int:
    return 0


async def run_dut(
    dut: DUT,
    memory: Memory,
    interrupts: InterruptSchedule = no_interrupts,
    requests: list[BusRequest] | None = None,
    coprocessor: Coprocessor2 | None = None,
) -> int:
    clock = Clock(dut.clk, 10, unit="ns")
    clock.start(start_high=False)
    try:
        return await clocked_run(dut, memory, interrupts, requests, coprocessor or Coprocessor2())
    finally:
        clock.stop()


@dataclass
class BusResponse:
    data: int
    error: bool
    wait_cycles: int


class BusTiming:
    def __init__(self, randomizer: random.Random | None) -> None:
        self.randomizer = randomizer

    def wait_cycles(self) -> int:
        if self.randomizer is None or self.randomizer.random() < 0.6:
            return 0
        return self.randomizer.randint(1, 4)

    def stall(self) -> bool:
        return self.randomizer is not None and self.randomizer.random() < 0.1

    def idle_data(self) -> int:
        return 0xDEAD_BEEF if self.randomizer is None else self.randomizer.getrandbits(32)

    def idle_error(self) -> int:
        return 0 if self.randomizer is None else self.randomizer.getrandbits(1)


BUS_TIMING = BusTiming(random.Random(0x3A17 + BIG_ENDIAN) if WAIT_STATES else None)


def drive_response(wait: Any, data: Any, error: Any, response: BusResponse | None) -> bool:
    if response is not None and response.wait_cycles == 0:
        data.value = response.data
        error.value = int(response.error)
        wait.value = 0
        return False
    data.value = BUS_TIMING.idle_data()
    error.value = BUS_TIMING.idle_error()
    if response is not None:
        response.wait_cycles -= 1
        waiting = True
    else:
        waiting = BUS_TIMING.stall()
    wait.value = int(waiting)
    return waiting


async def clocked_run(
    dut: DUT,
    memory: Memory,
    interrupts: InterruptSchedule,
    requests: list[BusRequest] | None,
    coprocessor: Coprocessor2,
) -> int:
    reset_cycles = 3
    dut.reset.value = 1
    dut.instruction_data.value = 0
    dut.data_read_data.value = 0
    dut.instruction_bus_error.value = 0
    dut.data_bus_error.value = 0
    dut.instruction_wait.value = 0
    dut.data_wait.value = 0
    dut.hardware_interrupts.value = 0
    dut.cop2_read_data.value = 0
    dut.cop2_busy.value = 0
    coprocessor_busy_cycles = 0
    instruction_response: BusResponse | None = None
    data_response: BusResponse | None = None
    instruction_waiting = data_waiting = False

    for cycle in range(MAX_CYCLES):
        await FallingEdge(dut.clk)
        if HAS_COP2 and cycle >= reset_cycles:
            dut.cop2_read_data.value = (
                BUS_TIMING.idle_data() if coprocessor_busy_cycles
                else coprocessor.read(dut.cop2_read_address.value.to_unsigned())
            )
        if cycle == 0 or HAS_COP2:
            await ReadOnly()
        coprocessor_write = HAS_COP2 and cycle >= reset_cycles and bool(int(dut.cop2_write_enable.value))
        coprocessor_write_address = dut.cop2_write_address.value.to_unsigned() if coprocessor_write else 0
        coprocessor_write_data = dut.cop2_write_data.value.to_unsigned() if coprocessor_write else 0
        coprocessor_command = HAS_COP2 and cycle >= reset_cycles and bool(int(dut.cop2_command_enable.value))
        command = dut.cop2_command.value.to_unsigned() if coprocessor_command else 0
        fetch = bool(int(dut.instruction_read_enable.value))
        instruction_address = dut.instruction_address.value.to_unsigned() if fetch else 0
        read = cycle >= reset_cycles and bool(int(dut.data_read_enable.value))
        enables = dut.data_byte_enable.value.to_unsigned() if cycle >= reset_cycles else 0
        assert not (read and enables), f"simultaneous read and write at cycle {cycle}"
        assert not ((fetch or read or enables) and (instruction_waiting or data_waiting)), (
            f"request while a wait input is high at cycle {cycle}"
        )
        data_address = dut.data_address.value.to_unsigned() if read or enables else 0
        write_data = dut.data_write_data.value.to_unsigned() if enables else 0
        isolated = FORWARDS_ISOLATED_ACCESSES and bool(read or enables) and bool(int(dut.data_isolated.value))
        target = memory.isolated_cache if isolated and memory.isolated_cache is not None else memory
        error = bool(read or enables) and target.bus_error(data_address)
        if requests is not None and cycle >= reset_cycles:
            if fetch:
                requests.append(("instruction", instruction_address, int(dut.instruction_cacheable.value)))
            if read or enables:
                requests.append(("data", data_address, int(dut.data_cacheable.value)))
        await RisingEdge(dut.clk)
        if coprocessor_write:
            coprocessor.write(coprocessor_write_address, coprocessor_write_data)
        if coprocessor_command:
            assert not coprocessor_busy_cycles, f"COP2 command while busy at cycle {cycle}"
            coprocessor.command(command)
            coprocessor_busy_cycles = coprocessor.busy_cycles(command)
        else:
            coprocessor_busy_cycles = max(coprocessor_busy_cycles - 1, 0)
        if HAS_COP2:
            dut.cop2_busy.value = int(coprocessor_busy_cycles > 0)
        if not instruction_waiting:
            instruction_response = None
        if not data_waiting:
            data_response = None
        if read or enables:
            target.record_request(data_address, enables, write_data)
            data_read = target.bus_read(data_address) if read and not error else BUS_TIMING.idle_data()
            data_response = BusResponse(data_read, error, BUS_TIMING.wait_cycles())
        if enables and not error:
            target.bus_write(data_address, enables, write_data)
            if target is memory and data_address & ~3 == HALT_ADDRESS:
                await ClockCycles(dut.clk, 4)
                return cycle - reset_cycles
        if fetch:
            instruction_response = BusResponse(
                memory.bus_read(instruction_address),
                memory.bus_error(instruction_address),
                BUS_TIMING.wait_cycles(),
            )
        instruction_waiting = drive_response(
            dut.instruction_wait, dut.instruction_data, dut.instruction_bus_error, instruction_response
        )
        data_waiting = drive_response(dut.data_wait, dut.data_read_data, dut.data_bus_error, data_response)
        dut.reset.value = int(cycle + 1 < reset_cycles)
        dut.hardware_interrupts.value = interrupts(cycle - reset_cycles, memory)
    raise AssertionError(f"no halt after {MAX_CYCLES} cycles")


async def check_program(
    dut: DUT, program: str, data: dict[int, int] | None = None, code_base: int = KERNEL_CODE_BASE
) -> Memory:
    return await compare_with_reference(dut, build_memory(program, data or {}, code_base))


async def compare_with_reference(
    dut: DUT, hardware: Memory, requests: list[BusRequest] | None = None
) -> Memory:
    reference = copy.deepcopy(hardware)
    machine = Machine(reference, RESET_VECTOR, HALT_ADDRESS, PROFILE)
    machine.run(MAX_CYCLES)

    coprocessor = Coprocessor2()
    cycles = await run_dut(dut, hardware, requests=requests, coprocessor=coprocessor)
    dut._log.info(f"{machine.retired} instructions, {machine.exceptions_taken} exceptions, {cycles} cycles")
    assert coprocessor.commands == machine.coprocessor2.commands, "COP2 commands differ from the reference model"
    assert coprocessor.registers == machine.coprocessor2.registers, "COP2 registers differ from the reference model"

    compare_memories("memory", reference, hardware)
    if reference.isolated_cache is not None and hardware.isolated_cache is not None:
        compare_memories("isolated cache", reference.isolated_cache, hardware.isolated_cache)
    return hardware


def compare_memories(name: str, reference: Memory, hardware: Memory) -> None:
    for index, (want, seen) in enumerate(zip_longest(reference.transactions, hardware.transactions)):
        assert want == seen, f"{name} request {index} (address, lanes, data): expected {want}, got {seen}"

    expected, got = reference.nonzero(), hardware.nonzero()
    differences = sorted(
        set(expected) ^ set(got) | {address for address in expected if got.get(address) != expected[address]}
    )
    report = [
        f"{address:#010x}: got {got.get(address, 0):#04x}, expected {expected.get(address, 0):#04x}"
        for address in differences
    ]
    assert not differences, f"{name} differs from the reference model:\n" + "\n".join(report[:40])


def exception_log(memory: Memory) -> list[dict[str, int]]:
    count = memory.read(EXCEPTION_LOG, 4) // 16
    fields = ("cause", "exception_program_counter", "bad_virtual_address", "status")
    return [
        {name: memory.read(EXCEPTION_LOG + 16 * entry + 4 * (offset + 1), 4) for offset, name in enumerate(fields)}
        for entry in range(count)
    ]


def dumped_register(memory: Memory, register: int) -> int:
    return memory.read(DUMP_BASE + 4 * register, 4)


async def run_vectors(dut: DUT, lines: list[str], words: int) -> Memory:
    memory = build_memory("\n".join(lines), {})
    await run_dut(dut, memory)
    # Unwritten memory reads as zero, which is a valid result for many vectors.
    writes = [(addr, lanes) for addr, lanes, _ in memory.transactions if DATA_BASE <= addr < EXCEPTION_LOG]
    assert writes == [(DATA_BASE + 4 * index, 0xF) for index in range(words)]
    return memory


@cocotb.test()
async def arithmetic_boundaries(dut: DUT) -> None:
    for batch in batched(arithmetic_vectors(), 256):
        lines = []
        for index, (source, _) in enumerate(batch):
            lines.extend([f"li $t2, {SENTINEL}", source, f"sw $t2, {DATA_BASE + 4 * index}($0)"])
        memory = await run_vectors(dut, lines, len(batch))
        for index, (source, result) in enumerate(batch):
            expected = SENTINEL if result is None else result & MASK
            got = memory.read(DATA_BASE + 4 * index, 4)
            assert got == expected, f"{source}\ngot {got:#010x}, expected {expected:#010x}"
        codes = [event["cause"] for event in exception_log(memory)]
        assert codes == [12 << 2 for _, result in batch if result is None]


@cocotb.test()
async def muldiv_boundaries(dut: DUT) -> None:
    for batch in batched(muldiv_vectors(), 128):
        lines = []
        for index, (source, _, _) in enumerate(batch):
            address = DATA_BASE + 8 * index
            lines.extend([source, "mfhi $t2", "mflo $t3", f"sw $t2, {address}($0)", f"sw $t3, {address + 4}($0)"])
        memory = await run_vectors(dut, lines, 2 * len(batch))
        assert not exception_log(memory)
        for index, (source, hi, lo) in enumerate(batch):
            address = DATA_BASE + 8 * index
            got = memory.read(address, 4), memory.read(address + 4, 4)
            assert got == (hi & MASK, lo & MASK), f"{source}\nHI/LO {got}"
        _, last_hi, last_lo = batch[-1]
        assert (memory.read(HI_DUMP, 4), memory.read(LO_DUMP, 4)) == (last_hi & MASK, last_lo & MASK)


@cocotb.test()
async def pipeline_dependencies(dut: DUT) -> None:
    for name, source in hazard_programs(BIG_ENDIAN, LOAD_DELAY):
        dut._log.info(f"producer {name}")
        memory = await check_program(dut, source)
        assert not exception_log(memory), name


@cocotb.test()
async def forwarding_priority(dut: DUT) -> None:
    memory = await check_program(dut, """
        addiu $t0, $0, 7
        addiu $t0, $0, 13
        addu $s0, $t0, $t0
        addiu $t1, $0, 22
        addiu $t2, $0, 5
        subu $s1, $t1, $t2
        addiu $0, $t1, 1
        addu $s2, $0, $0
        lw $t3, 0x4000($0)
        addu $t3, $t3, $t3
        beq $t3, $s0, taken
        addiu $s3, $t3, 1
        addiu $s3, $0, -1
    taken:
        jal leaf
        move $s4, $ra
    after_call:
        la $t4, after_call
        subu $s5, $s4, $t4
        b done
        nop
    leaf:
        jr $ra
        nop
    done:
        nop
    """, {0x4000: 13})
    assert [dumped_register(memory, reg) for reg in (16, 17, 18, 19, 21)] == [26, 17, 0, MASK if LOAD_DELAY else 27, 0]


@cocotb.test()
async def forwarding_chain(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $t0, 0x12345678
        addiu $t1, $t0, 1
        addu $t2, $t1, $t0
        sll $t3, $t2, 4
        srav $t4, $t3, $t1
        xor $t5, $t4, $t3
        lui $t6, 0xdead
        or $t6, $t6, $t5
        sw $t6, 0x4000($0)
        lw $t7, 0x4000($0)
        addu $s0, $t7, $t7
        add $s1, $s0, $t0
        sub $s2, $s1, $t1
        slt $s3, $s2, $s1
        sltu $s4, $s1, $s2
        nor $s5, $s4, $s3
        sra $s6, $s5, 31
        srl $s7, $s5, 31
    """)
    assert dumped_register(memory, 9) == 0x1234_5679


@cocotb.test(skip=LOAD_DELAY)
async def load_use_and_branch_on_load(dut: DUT) -> None:
    await check_program(dut, """
        li $a0, 7
        sw $a0, 0x4000($0)
        lw $a1, 0x4000($0)
        beq $a1, $a0, same
        addiu $v0, $0, 1
        addiu $v0, $v0, 100
    same:
        lw $a2, 0x4000($0)
        addu $a3, $a2, $a2
        bne $a3, $a0, different
        addiu $v1, $a3, 3
        addiu $v1, $v1, 200
    different:
        lw $t1, 0x4000($0)
        addiu $t2, $t1, 1
        la $t4, back
        sw $t4, 0x4010($0)
        lw $t5, 0x4010($0)
        jr $t5
        addiu $t6, $t5, 0
        addiu $t7, $0, 99
    back:
        addiu $s0, $t6, 1
    """)


@cocotb.test(skip=not LOAD_DELAY)
async def load_delay_slots(dut: DUT) -> None:
    memory = await check_program(dut, f"""
        li $t0, 7
        sw $t0, 0x4000($0)
        li $t1, 11
        sw $t1, 0x4004($0)
        li $t1, 1
        lw $t1, 0x4000($0)
        addu $s0, $t1, $0
        addu $s1, $t1, $0
        lw $t2, 0x4000($0)
        addiu $t2, $0, 5
        addu $s2, $t2, $0
        li $t3, 3
        lw $t3, 0x4000($0)
        beq $t3, $t0, branch_saw_new_value
        nop
        addiu $s3, $0, 1
    branch_saw_new_value:
        li $t4, 0x1234
        mtc0 $t4, $14
        li $t5, 9
        mfc0 $t5, $14
        addu $s4, $t5, $0
        addu $s5, $t5, $0
        li $t6, 3
        lw $t6, 0x4000($0)
        lw $t6, 0x4004($0)
        addu $s6, $t6, $0
        addu $s7, $t6, $0
        li $t7, 0x40400000
        mtc0 $t7, $12
        mtc2 $t0, $3
        li $t8, 4
        mfc2 $t8, $3
        addu $v0, $t8, $0
        addu $v1, $t8, $0
        li $a0, -1
        {"lwl" if BIG_ENDIAN else "lwr"} $a0, 0x4001($0)
        {"lwr" if BIG_ENDIAN else "lwl"} $a0, 0x4004($0)
        nop
        addu $a1, $a0, $0
        li $a2, 3
        lw $a3, 0x4000($0)
        lw $a2, 0x4000($0)
        beq $a2, $a3, held_branch_saw_new_value
        nop
        addiu $t9, $0, 1
    held_branch_saw_new_value:
        nop
    """)
    assert exception_log(memory) == []
    assert [dumped_register(memory, register) for register in range(16, 24)] == [1, 7, 5, 1, 9, 0x1234, 3, 11]
    assert [dumped_register(memory, register) for register in (2, 3)] == [4, 7]
    assert dumped_register(memory, 5) == memory.read(0x4001, 4)
    assert [dumped_register(memory, register) for register in (6, 7, 25)] == [7, 7, 1]


@cocotb.test(skip=not LOAD_DELAY)
async def consecutive_loads(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $t0, 7
        sw $t0, 0x4000($0)
        li $t0, 11
        sw $t0, 0x4004($0)
        li $t0, 13
        sw $t0, 0x4008($0)
        lui $t9, 0x8800
        li $t1, 3
        lw $t1, 0x4000($0)
        lw $t1, 0x4004($0)
        lw $t1, 0x4008($0)
        move $s0, $t1
        move $s1, $t1
        li $t2, 3
        lw $t2, 0x4000($0)
        lw $t2, 0x4001($0)
        move $s2, $t2
        li $t3, 3
        lw $t3, 0x4000($0)
        lw $t3, 0($t9)
        move $s3, $t3
        li $t4, -1
        lwr $t4, 0x4001($0)
        lwl $t4, 0x4004($0)
        move $s4, $t4
        move $s5, $t4
        li $t5, 3
        lw $t5, 0x4000($0)
        lw $t5, 0x4004($0)
        beq $t5, $0, done
        addu $s6, $t5, $0
        li $t6, 3
        li $t7, 5
        lw $t6, 0x4000($0)
        lw $t7, 0x4004($0)
        move $s7, $t7
    done:
        nop
    """)
    assert [entry["cause"] >> 2 & 31 for entry in exception_log(memory)] == [4, 7]
    assert [dumped_register(memory, register) for register in (16, 17, 18, 19, 20, 22, 23)] == [3, 13, 7, 7, MASK, 11, 5]
    assert dumped_register(memory, 21) == memory.read(0x4001, 4)


@cocotb.test(skip=not LOAD_DELAY)
async def load_completes_when_delay_slot_faults(dut: DUT) -> None:
    memory = build_memory("""
        li $t0, 7
        sw $t0, 0x4000($0)
        li $t1, 3
        lw $t1, 0x4000($0)
        mtc2 $t1, $0
        li $t2, 3
        lw $t2, 0x4000($0)
        mtc2 $t2, $1
        mfc2 $s0, $0
        mfc2 $s1, $1
    """, {})
    handler = """
        mfc0 $k0, $12
        lui $k1, 0x4000
        or $k0, $k0, $k1
        mtc0 $k0, $12
        mfc0 $k0, $14
        nop
        jr $k0
        rfe
    """
    vector = RESET_VECTOR + 0x180
    memory.load_words(physical_address(vector), assemble(handler, vector))
    await compare_with_reference(dut, memory)
    assert [dumped_register(memory, register) for register in (16, 17)] == [7, 3]


@cocotb.test()
async def every_branch_condition(dut: DUT) -> None:
    conditions = [
        ("beq $s0, $s1", "bne $s0, $s1"),
        ("blez $s0", "bgtz $s0"),
        ("bltz $s0", "bgez $s0"),
        ("bltzal $s0", "bgezal $s0"),
    ]
    values = [(0, 0), (5, 5), (5, 6), (0xFFFF_FFFF, 1), (0x8000_0000, 0)]
    lines = []
    label = 0
    for left, right in values:
        lines += [f"li $s0, {left}", f"li $s1, {right}"]
        for pair in conditions:
            for branch in pair:
                lines += [
                    f"{branch}, skip{label}",
                    "addiu $t0, $t0, 1",
                    "addiu $t1, $t1, 1",
                    f"skip{label}: sll $t2, $t2, 1",
                    "addu $t2, $t2, $t1",
                    "addu $t3, $t3, $ra",
                ]
                label += 1
    await check_program(dut, "\n".join(lines))


@cocotb.test()
async def calls_and_loops(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $a0, 10
        jal sum
        addiu $s0, $0, 5
        move $s1, $v0
        la $t9, leaf
        jalr $s2, $t9
        nop
        b done
        nop
    sum:
        move $v0, $0
    loop:
        addu $v0, $v0, $a0
        addiu $a0, $a0, -1
        bgtz $a0, loop
        nop
        jr $ra
        nop
    leaf:
        addiu $s3, $s3, 42
        jr $s2
        addiu $s4, $s4, 1
    done:
        addiu $s5, $s0, 0
    """)
    assert dumped_register(memory, 17) == 55
    assert dumped_register(memory, 19) == 42


@cocotb.test()
async def byte_half_and_unaligned(dut: DUT) -> None:
    data = {0x4000: 0x8081_7F01, 0x4004: 0xFEDC_BA98, 0x4008: 0x0123_4567}
    lines = []
    for offset in range(4):
        lines += [f"lb $t0, {0x4000 + offset}($0)", f"lbu $t1, {0x4000 + offset}($0)",
                  "addu $s0, $s0, $t0", "xor $s1, $s1, $t1"]
    for offset in (0, 2):
        lines += [f"lh $t0, {0x4004 + offset}($0)", f"lhu $t1, {0x4004 + offset}($0)",
                  "addu $s2, $s2, $t0", "xor $s3, $s3, $t1"]
    for start in range(4):
        left, right = (start, start + 3) if BIG_ENDIAN else (start + 3, start)
        lines += ["li $t2, 0x11223344", f"lwl $t2, {0x4004 + left}($0)", f"lwr $t2, {0x4004 + right}($0)",
                  f"sw $t2, {0x4100 + 4 * start}($0)", f"swl $t2, {0x4201 + start}($0)",
                  f"swr $t2, {0x4211 + start}($0)", f"sb $t2, {0x4220 + start}($0)",
                  f"sh $t2, {0x4230 + 2 * (start & 1)}($0)"]
    await check_program(dut, "\n".join(lines), data)


@cocotb.test()
async def multiply_and_divide(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $s0, -7
        li $s1, 3
        mult $s0, $s1
        mflo $t0
        mfhi $t1
        multu $s0, $s1
        mfhi $t2
        mflo $t3
        div $s0, $s1
        mflo $t4
        mfhi $t5
        divu $s0, $s1
        addiu $s2, $s1, 1
        mflo $t6
        mfhi $t7
        mthi $s0
        mtlo $s1
        mfhi $t8
        mflo $t9
        div $s0, $0
        mflo $a0
        mfhi $a1
        li $s3, 0x10000
        mult $s3, $s3
        lw $a2, 0x4000($0)
        mfhi $a3
        addu $v0, $a3, $a2
        mult $s3, $s1
        mult $s1, $s1
        mflo $v1
    """)
    assert dumped_register(memory, 8) == (-21) & 0xFFFF_FFFF
    assert dumped_register(memory, 12) == (-2) & 0xFFFF_FFFF
    assert dumped_register(memory, 7) == 1


@cocotb.test()
async def synchronous_exceptions(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $s0, 0x7fffffff
        addiu $s1, $s0, 1
        add $t0, $s0, $s0
        addi $t1, $s0, 1
        sub $t2, $s1, $s0
        addu $t3, $s0, $s0
        syscall
        break 7
        .word 0xfc000000
        .word 0x46000000
        .word 0x4c000000
        .word 0x42000003
        li $s2, 0x4001
        lw $t4, 0($s2)
        lh $t5, 0($s2)
        lbu $t6, 0($s2)
        sw $s0, 0($s2)
        sh $s0, 2($s2)
        sb $s0, 0($s2)
        mfc0 $s3, $15
    """)
    log = exception_log(memory)
    codes = [entry["cause"] >> 2 & 31 for entry in log]
    assert codes == [12, 12, 12, 8, 9, 10, 11, 11, 10, 4, 4, 5, 5], codes
    assert [entry["cause"] >> 28 & 3 for entry in log][6:8] == [1, 3]
    assert log[9]["bad_virtual_address"] == 0x4001
    assert dumped_register(memory, 8) == 0


@cocotb.test()
async def precise_exceptions(dut: DUT) -> None:
    # Each fault has a known PC. The handler resumes at $s7 so neither the
    # fall-through nor the branch target may execute the younger instruction.
    faults = (
        ("addi $t0, $s0, 1", 12, None),
        ("syscall", 8, None),
        ("break", 9, None),
        (".word 0xfc000000", 10, None),
        (".word 0x48000000", 11, None),
        ("lw $t0, 0x4001($0)", 4, 0x4001),
        ("sw $s1, 0x4002($0)", 5, 0x4002),
        *((
            ("lw $t0, 0x1000($0)", 2, 0x1000),
            ("sw $s1, 0x1004($0)", 3, 0x1004),
            ("sw $s1, 0x3010($0)", 1, 0x3010),
        ) if HAS_TLB else (
            ("mfc0 $t0, $4", 10, None),
            ("mfc0 $t0, $0", 10, None),
            ("tlbp", 10, None),
        )),
        ("lw $t0, 0($s4)", 7, None),
        ("sw $s1, 4($s4)", 7, None),
    )
    branches = ("", "beq $0, $0, target", "bne $0, $0, target", "j target")
    younger = ("addiu $s2, $s2, 1", "sw $s1, 0x4000($0)", "mtc0 $s1, $4",
               "mult $s1, $s1", "tlbwi", "jal escaped")
    for bev, poison in product((0, 0x0040_0000), younger):
        dut._log.info(f"BEV={bool(bev)}, younger instruction {poison}")
        lines = [
            "li $s0, 0x7fffffff", "li $s1, 0x12345678", "lui $s4, 0x8800",
            "li $t1, 0x800", "mtc0 $t1, $0", "li $t0, 0x55",
            f"li $t1, {bev | 0xD}", "mtc0 $t1, $12",
        ]
        expected = []
        badva = 0
        for i, ((instruction, code, address), branch) in enumerate(product(faults, branches)):
            epc = KERNEL_CODE_BASE + 0x200 + 64 * i
            lines.extend([
                f"la $s7, resume{i}", f".org {epc - 4}", "addiu $s3, $s3, 1",
                branch.replace("target", f"target{i}"), instruction,
                poison, "nop", "b escaped", "nop",
                f"target{i}: {poison}", "nop", "b escaped", "nop",
                f"resume{i}: sw $t0, {0x4100 + 4 * i}($0)",
            ])
            if address is not None:
                badva = address
            cause = (code << 2) | (0x8000_0000 if branch else 0) | (2 << 28 if code == 11 else 0)
            if code in (4, 5):
                cause |= CAUSE_WORD_ADDRESS_ERROR_COPROCESSOR
            if branch.startswith(("beq", "j")):
                cause |= CAUSE_BRANCH_TAKEN
            expected.append({
                "cause": cause, "exception_program_counter": epc,
                "bad_virtual_address": badva, "status": bev | 0x34,
            })
        finish = ("finish: tlbr", "mfc0 $s5, $10", "mfc0 $s6, $4") if HAS_TLB else ("finish: nop",)
        lines.extend(["b finish", "nop", "escaped: addiu $s2, $s2, 1", "jr $s7", "nop", *finish])
        memory = build_memory("\n".join(lines), {})
        vector = 0xBFC0_0100 if bev else 0x8000_0000
        handler = f"{USER_TLB_MISS_HANDLER}\n.org {vector + 0x80}\n{RECORD_EXCEPTION}\njr $s7\nrfe"
        memory.load_words(physical_address(vector), assemble(handler, vector))
        await compare_with_reference(dut, memory)
        assert exception_log(memory) == expected
        assert memory.read(REFILL_COUNT, 4) == (2 * len(branches) if HAS_TLB else 0)
        assert all(memory.read(0x4100 + 4 * i, 4) == 0x55 for i in range(len(expected)))
        assert dumped_register(memory, 19) == len(expected)  # older increments committed
        assert dumped_register(memory, 18) == dumped_register(memory, 31) == 0
        if HAS_TLB:
            assert dumped_register(memory, 21) == 0xC000_8000  # unchanged TLB slot 8
            assert dumped_register(memory, 22) & 0xFFE0_0000 == 0  # Context.PTEBase
        assert memory.read(HI_DUMP, 4) == memory.read(LO_DUMP, 4) == 0
        assert memory.read(0x4000, 4) == memory.read(0x3010, 4) == 0


@cocotb.test()
async def exceptions_in_delay_slots(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $s0, 0x7fffffff
        bne $0, $0, skip_one
        syscall
        addiu $t0, $0, 1
    skip_one:
        beq $0, $0, skip_two
        add $t1, $s0, $s0
        addiu $t2, $0, 2
    skip_two:
        addiu $t3, $0, 3
        jal leaf
        lw $t4, 1($0)
        addiu $t5, $0, 5
        b done
        nop
    leaf:
        jr $ra
        nop
    done:
        addiu $t6, $0, 6
    """)
    log = exception_log(memory)
    assert [entry["cause"] >> 31 for entry in log] == [1, 1, 1], log


@cocotb.test()
async def control_transfer_in_taken_delay_slot(dut: DUT) -> None:
    memory = await check_program(dut, """
        b first
        .word 0x10000003
        b done
        nop
    first:
        addiu $s0, $s0, 1
        addiu $s0, $s0, 10
        addiu $s0, $s0, 100
        addiu $s0, $s0, 1000
        la $t0, cached
        lui $t1, 0x2000
        subu $t0, $t0, $t1
        jr $t0
        jal called
        b done
        nop
    cached:
        addiu $s1, $s1, 1
        addiu $s1, $s1, 10
        b done
        nop
    called:
        move $s2, $ra
        subu $s2, $s2, $t0
        bgezal $0, linked
        nop
    linked:
        srl $s3, $ra, 28
        b second
        .word 0x04110002
        b done
        nop
    second:
        addiu $s4, $s4, 1
        addiu $s4, $s4, 10
        b done
        nop
    done:
        nop
    """)
    assert exception_log(memory) == []
    assert [dumped_register(memory, register) for register in range(16, 21)] == [1001, 1, 4, 9, 1]


@cocotb.test()
async def every_regimm_encoding(dut: DUT) -> None:
    lines = []
    expected = []
    for negative, rt in product((False, True), range(32)):
        address = DATA_BASE + 8 * len(expected)
        lines += [
            f"li $s0, {-5 if negative else 5}", "li $ra, 0", "li $s1, 1", f".word {0x0600_0002 | rt << 16:#x}", "nop",
            "move $s1, $0", "sltu $s2, $0, $ra", f"sw $s1, {address}($0)", f"sw $s2, {address + 4}($0)",
        ]
        expected.append((int(negative != bool(rt & 1)), int(rt in (0x10, 0x11))))
    memory = await check_program(dut, "\n".join(lines))
    assert exception_log(memory) == []
    outcomes = [
        (memory.read(DATA_BASE + 8 * index, 4), memory.read(DATA_BASE + 8 * index + 4, 4))
        for index in range(len(expected))
    ]
    assert outcomes == expected


@cocotb.test()
async def fetch_address_error_returns_to_caller(dut: DUT) -> None:
    memory = await check_program(dut, """
        la $t9, target
        addiu $t9, $t9, 2
        jalr $t9
        nop
        addiu $s0, $0, 42
        b done
        nop
    target:
        addiu $s1, $0, 1
    done:
        nop
    """)
    log = exception_log(memory)
    assert len(log) == 1 and log[0]["cause"] >> 2 & 31 == 4
    assert log[0]["bad_virtual_address"] == log[0]["exception_program_counter"]
    assert dumped_register(memory, 16) == 42


@cocotb.test()
async def user_mode_and_rfe(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $t0, 0x00400008
        mtc0 $t0, $12
        la $t1, user
        jr $t1
        rfe
    user:
        lui $t2, 0x8000
        lw $t3, 4($t2)
        sw $t0, 8($t2)
        mfc0 $t4, $12
        rfe
        jalr $t2
        nop
        addiu $s0, $0, 7
    """, code_base=0x6000)
    log = exception_log(memory)
    codes = [entry["cause"] >> 2 & 31 for entry in log]
    assert codes[:5] == [4, 5, 11, 11, 4], codes
    assert log[0]["status"] & 0x3F == 0b001000, hex(log[0]["status"])


@cocotb.test()
async def software_interrupt(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $t0, 0x00400101
        mtc0 $t0, $12
        addiu $s0, $0, 1
        li $t1, 0x100
        mtc0 $t1, $13
        addiu $s1, $0, 2
        addiu $s2, $0, 3
    """)
    log = exception_log(memory)
    assert len(log) == 1 and log[0]["cause"] >> 2 & 31 == 0
    assert dumped_register(memory, 17) == 2 and dumped_register(memory, 18) == 3


@cocotb.test()
async def hardware_interrupt(dut: DUT) -> None:
    program = """
        li $t0, 0x00400401
        mtc0 $t0, $12
    loop:
        addiu $s0, $s0, 1
        lw $t1, 0x5000($0)
        beq $t1, $0, loop
        nop
    """
    memory = build_memory(program, {})

    def raise_line_until_handled(cycle: int, memory: Memory) -> int:
        return int(cycle >= (4800 if WAIT_STATES else 1200) and memory.read(EXCEPTION_LOG + 4, 4) == 0)

    await run_dut(dut, memory, raise_line_until_handled)
    log = exception_log(memory)
    assert len(log) >= 1, "interrupt never taken"
    assert log[0]["cause"] >> 2 & 31 == 0
    assert log[0]["cause"] >> 10 & 1 == 1, hex(log[0]["cause"])
    assert KERNEL_CODE_BASE <= log[0]["exception_program_counter"] < KERNEL_CODE_BASE + 0x400
    assert dumped_register(memory, 16) > 5


@cocotb.test(skip=not HAS_TLB)
async def tlb_registers_and_instructions(dut: DUT) -> None:
    memory = await check_program(dut, f"""
        li $s1, 8
        li $s2, 64
        lui $s3, 0x1000
    fill:
        sll $t0, $s1, 8
        mtc0 $t0, $0
        sll $t1, $s1, 12
        addu $t1, $t1, $s3
        sll $t2, $s1, 6
        or $t1, $t1, $t2
        mtc0 $t1, $10
        sll $t3, $s1, 14
        andi $t4, $s1, 15
        sll $t4, $t4, 8
        or $t3, $t3, $t4
        mtc0 $t3, $2
        tlbwi
        addiu $s1, $s1, 1
        bne $s1, $s2, fill
        nop

        li $t0, 0x800
        mtc0 $t0, $0
        tlbr
        mfc0 $t1, $10
        sw $t1, 0x4300($0)
        mfc0 $t1, $2
        sw $t1, 0x4304($0)
        li $t0, 0x3f00
        mtc0 $t0, $0
        tlbr
        mfc0 $t1, $10
        sw $t1, 0x4308($0)
        mfc0 $t1, $2
        sw $t1, 0x430c($0)

        li $t0, 0x1000a280
        mtc0 $t0, $10
        tlbp
        mfc0 $t1, $0
        sw $t1, 0x4310($0)
        li $t0, 0x1000a2c0
        mtc0 $t0, $10
        tlbp
        mfc0 $t1, $0
        sw $t1, 0x4314($0)
        li $t0, 0x1000b000
        mtc0 $t0, $10
        tlbp
        mfc0 $t1, $0
        sw $t1, 0x4318($0)
        li $t0, 0x00001000
        mtc0 $t0, $10
        tlbp
        mfc0 $t1, $0
        sw $t1, 0x431c($0)

        li $t0, -1
        mtc0 $t0, $0
        mfc0 $t1, $0
        sw $t1, 0x4320($0)
        mtc0 $t0, $2
        mfc0 $t1, $2
        sw $t1, 0x4324($0)
        mtc0 $t0, $4
        mfc0 $t1, $4
        sw $t1, 0x4328($0)
        mtc0 $t0, $10
        mfc0 $t1, $10
        sw $t1, 0x432c($0)
        mtc0 $t0, $1
        mfc0 $t1, $1
        srl $t2, $t1, 8
        sltiu $t3, $t2, 8
        sw $t3, 0x4330($0)
        sltiu $t3, $t2, 64
        sw $t3, 0x4334($0)
        andi $t3, $t1, 0xff
        sw $t3, 0x4338($0)

        li $t0, 0x200000c0
        mtc0 $t0, $10
        li $t0, 0x12345f00
        mtc0 $t0, $2
        mtc0 $0, $0
        tlbwr
        mtc0 $0, $2
        tlbp
        mfc0 $t1, $0
        srl $t2, $t1, 8
        sltiu $t3, $t2, 8
        sw $t3, 0x4340($0)
        move $t2, $0
        srl $t3, $t1, 31
        sw $t3, 0x4344($0)
        mtc0 $0, $10
        tlbr
        mfc0 $t1, $10
        sw $t1, 0x4348($0)
        mfc0 $t1, $2
        sw $t1, 0x434c($0)
        mtc0 $0, $0

        li $s1, {RANDOM_SAMPLES}
        li $s4, 63
        li $s5, 8
    sample_random:
        mfc0 $t1, $1
        srl $t1, $t1, 8
        sltu $t2, $t1, $s4
        beq $t2, $0, not_lower
        addiu $s1, $s1, -1
        move $s4, $t1
    not_lower:
        sltu $t2, $s5, $t1
        beq $t2, $0, not_higher
        nop
        move $s5, $t1
    not_higher:
        nop
        bne $s1, $0, sample_random
        nop
        sw $s4, 0x4350($0)
        sw $s5, 0x4354($0)
        move $t1, $0
        move $t2, $0
        move $s4, $0
        move $s5, $0
    """)
    stored = [memory.read(0x4300 + 4 * offset, 4) for offset in range(22)]
    assert stored[0:4] == [0x1000_8200, 0x0002_0800, 0x1003_FFC0, 0x000F_CF00], [hex(word) for word in stored[0:4]]
    assert stored[4:8] == [0x0000_0A00, 0x8000_0A00, 0x0000_0B00, 0x8000_0B00], [hex(word) for word in stored[4:8]]
    assert stored[8:12] == [0x8000_3F00, 0xFFFF_FF00, 0xFFE0_0000, 0xFFFF_FFC0], [hex(word) for word in stored[8:12]]
    assert stored[12:15] == [0, 1, 0]
    assert stored[16:20] == [0, 0, 0x2000_00C0, 0x1234_5F00], [hex(word) for word in stored[16:20]]
    assert stored[20:22] == [8, 63], stored[20:22]


@cocotb.test(skip=not HAS_TLB)
async def address_translation(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $t0, 0x800
        mtc0 $t0, $0
        li $t0, 0x00010140
        mtc0 $t0, $10
        li $t0, 0x00004600
        mtc0 $t0, $2
        tlbwi
        li $t0, 0x900
        mtc0 $t0, $0
        li $t0, 0x00020000
        mtc0 $t0, $10
        li $t0, 0x1fc01300
        mtc0 $t0, $2
        tlbwi
        li $t0, 0x00000140
        mtc0 $t0, $10

        li $s0, 0x00010000
        li $t1, 0x5a5a1234
        sw $t1, 0x20($s0)
        lw $t2, 0x4020($0)
        sw $t2, 0x4500($0)
        lw $t3, 0x24($s0)
        sw $t3, 0x4504($0)

        li $t0, 0x00000180
        mtc0 $t0, $10
        lw $t3, 0x20($s0)
        mfc0 $t4, $4
        sw $t4, 0x4508($0)
        mfc0 $t5, $10
        sw $t5, 0x450c($0)
        mtc0 $0, $10

        sw $t1, 0x3010($0)
        lw $t6, 0x3010($0)
        lw $t7, 0x2000($0)
        sw $t7, 0x2004($0)
        lw $t8, 0x1008($0)
        sh $t8, 0x100a($0)
        lui $s1, 0xc000
        lw $t9, 0($s1)
        lui $s1, 0xd000
        sb $t9, 3($s1)

        li $t9, 0x1000
        jalr $t9
        nop
        lui $t9, 0xd000
        jalr $t9
        nop
        li $t9, 0x2000
        jalr $t9
        nop

        la $t0, aliased
        andi $t0, $t0, 0xfff
        lui $t1, 2
        or $t0, $t0, $t1
        jalr $t0
        nop
        b done
        nop
    aliased:
        addiu $s5, $s5, 1
        jr $ra
        addiu $s6, $s6, 2
    done:
        nop
    """, {0x4024: 0xCAFE_F00D})
    log = exception_log(memory)
    codes = [entry["cause"] >> 2 & 31 for entry in log]
    assert codes == [2, 1, 2, 3, 2, 3, 2, 3, 2, 2, 2], codes
    assert [entry["bad_virtual_address"] for entry in log][:3] == [0x0001_0020, 0x0000_3010, 0x0000_2000]
    assert memory.read(REFILL_COUNT, 4) == 4
    assert [memory.read(0x4500 + 4 * offset, 4) for offset in range(4)] == [0x5A5A_1234, 0xCAFE_F00D, 0x40, 0x0001_0180]
    assert dumped_register(memory, 21) == 1 and dumped_register(memory, 22) == 2


@cocotb.test(skip=not HAS_TLB)
async def cacheable_requests(dut: DUT) -> None:
    noncacheable_mappings = {11: (0x0000_8000, 0x0000_8F00), 12: (0x0000_9000, 0x0000_9F00)}
    memory = build_memory("""
        lui $s0, 0x8000
        lui $s1, 0xa000
        li $t0, 0x1234
        sw $t0, 0x4100($s0)
        lw $t1, 0x4100($s0)
        sw $t0, 0x4200($s1)
        lw $t2, 0x4200($s1)
        sw $t0, 0x4300($0)
        lw $t3, 0x4300($0)
        li $s3, 0x8000
        sw $t0, 0x400($s3)
        lw $t4, 0x400($s3)
        ori $t9, $s0, 0x6800
        jalr $t9
        nop
        li $t9, 0x6c00
        jalr $t9
        nop
        li $t9, 0x9000
        jalr $t9
        nop
    """, {}, KERNEL_CODE_BASE, WIRED_MAPPINGS | noncacheable_mappings)
    for address in (0x6800, 0x6C00, 0x9000):
        memory.load_words(address, assemble("jr $ra\naddiu $s2, $s2, 1", 0))
    requests: list[BusRequest] = []
    await compare_with_reference(dut, memory, requests)
    assert exception_log(memory) == []
    assert dumped_register(memory, 18) == 3
    assert request_flags(requests, "data", range(0x4100, 0x4104)) == {1}, "KSEG0 data"
    assert request_flags(requests, "data", range(0x4200, 0x4204)) == {0}, "KSEG1 data"
    assert request_flags(requests, "data", range(0x4300, 0x4304)) == {1}, "mapped data, N clear"
    assert request_flags(requests, "data", range(0x8400, 0x8404)) == {0}, "mapped data, N set"
    assert request_flags(requests, "instruction", KSEG1_CODE) == {0}, "KSEG1 code"
    assert request_flags(requests, "instruction", range(0x6800, 0x6808)) == {1}, "KSEG0 code"
    assert request_flags(requests, "instruction", range(0x6C00, 0x6C08)) == {1}, "mapped code, N clear"
    assert request_flags(requests, "instruction", range(0x9000, 0x9008)) == {0}, "mapped code, N set"
    subroutine_fetches = subroutine_fetch_addresses(requests)
    assert subroutine_fetches == {0x6800, 0x6804, 0x6C00, 0x6C04, 0x9000, 0x9004}, sorted(map(hex, subroutine_fetches))


@cocotb.test(skip=HAS_TLB)
async def playstation_address_map(dut: DUT) -> None:
    memory = build_memory("""
        lui $s0, 0x8000
        lui $s1, 0xa000
        lui $s2, 0xfffe
        lui $s3, 0x2000
        li $t0, 0x1234
        sw $t0, 0x4100($0)
        lw $t1, 0x4100($0)
        sw $t0, 0x4200($s0)
        lw $t2, 0x4200($s0)
        sw $t0, 0x4300($s1)
        lw $t3, 0x4300($s1)
        sw $t0, 0x130($s2)
        lw $t4, 0x130($s2)
        sw $t0, 0x4400($s3)
        lw $t5, 0x4400($s3)
        li $t9, 0x6800
        jalr $t9
        nop
        ori $t9, $s0, 0x6c00
        jalr $t9
        nop
        ori $t9, $s2, 0x200
        jalr $t9
        nop
        ori $t9, $s3, 0x6800
        jalr $t9
        nop
    """, {})
    for address in (0x6800, 0x6C00, 0xFFFE_0200, 0x2000_6800):
        memory.load_words(address, assemble("jr $ra\naddiu $s4, $s4, 1", 0))
    requests: list[BusRequest] = []
    await compare_with_reference(dut, memory, requests)
    assert exception_log(memory) == []
    assert dumped_register(memory, 20) == 4
    assert [dumped_register(memory, register) for register in range(9, 14)] == [0x1234] * 5
    assert request_flags(requests, "data", range(0x4100, 0x4104)) == {1}, "KUSEG data"
    assert request_flags(requests, "data", range(0x4200, 0x4204)) == {1}, "KSEG0 data"
    assert request_flags(requests, "data", range(0x4300, 0x4304)) == {0}, "KSEG1 data"
    assert request_flags(requests, "data", range(0xFFFE_0130, 0xFFFE_0134)) == {0}, "KSEG2 data"
    assert request_flags(requests, "data", range(0x2000_4400, 0x2000_4404)) == {1}, "KUSEG data above 512 MB"
    assert request_flags(requests, "instruction", KSEG1_CODE) == {0}, "KSEG1 code"
    assert request_flags(requests, "instruction", range(0x6800, 0x6808)) == {1}, "KUSEG code"
    assert request_flags(requests, "instruction", range(0x6C00, 0x6C08)) == {1}, "KSEG0 code"
    assert request_flags(requests, "instruction", range(0xFFFE_0200, 0xFFFE_0208)) == {0}, "KSEG2 code"
    assert request_flags(requests, "instruction", range(0x2000_6800, 0x2000_6808)) == {1}, "KUSEG code above 512 MB"
    subroutine_fetches = subroutine_fetch_addresses(requests)
    assert subroutine_fetches == {
        0x6800, 0x6804, 0x6C00, 0x6C04, 0xFFFE_0200, 0xFFFE_0204, 0x2000_6800, 0x2000_6804,
    }, sorted(map(hex, subroutine_fetches))


@cocotb.test(skip=HAS_TLB)
async def playstation_cop0(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $s0, -1
        li $s1, -1
        li $s2, -1
        li $s3, -1
        li $s4, -1
        mfc0 $t0, $0
        mfc0 $t0, $1
        mfc0 $t0, $2
        mfc0 $t0, $4
        mfc0 $t0, $10
        tlbr
        tlbwi
        tlbwr
        tlbp
        .word 0xc0000000
        .word 0xe0000000
        li $t1, 0x1234
        mtc0 $t1, $0
        mtc0 $t1, $10
        mfc0 $s0, $15
        mfc0 $s1, $16
        li $t0, 0x00400008
        mtc0 $t0, $12
        la $t1, user
        jr $t1
        rfe
    user:
        mfc0 $s2, $17
        mfc0 $s3, $31
        mfc0 $s4, $12
    """, code_base=0x6000)
    log = exception_log(memory)
    codes = [entry["cause"] >> 2 & 31 for entry in log]
    assert codes[:12] == [10] * 9 + [11] * 3, codes
    assert [entry["cause"] >> 28 & 3 for entry in log][9:12] == [0, 0, 0]
    assert [dumped_register(memory, register) for register in range(16, 21)] == [2, 0, 0, 0, MASK]


COP2_ENABLED_STATUS = 0x4040_0101


def cop2_command_word(destination: int, source: int, control: int, busy_cycles: int) -> int:
    return busy_cycles << 15 | control << 10 | source << 5 | destination


@cocotb.test(skip=not HAS_COP2)
async def coprocessor2_transfers_and_commands(dut: DUT) -> None:
    long_command = cop2_command_word(6, 3, 3, 15)
    memory = await check_program(dut, f"""
        li $t0, {COP2_ENABLED_STATUS & ~1}
        mtc0 $t0, $12
        li $t1, 0x11111111
        mtc2 $t1, $3
        mfc2 $s0, $3
        ctc2 $t1, $3
        cfc2 $s1, $3
        lwc2 $4, 0x4000($0)
        mfc2 $s2, $4
        lwc2 $5, 0x4004($0)
        swc2 $5, 0x4008($0)
        cop2 {long_command}
        mfc2 $s3, $6
        cop2 {cop2_command_word(7, 4, 3, 7)}
        swc2 $7, 0x400c($0)
        cop2 {cop2_command_word(8, 5, 3, 15)}
        mtc2 $t1, $9
        cop2 {cop2_command_word(9, 8, 3, 3)}
        mfc2 $s4, $9
        lwc2 $10, 0x4000($0)
        cop2 {cop2_command_word(10, 10, 3, 0)}
        mfc2 $s7, $10
        bc2f coprocessor_false
        addiu $s5, $s5, 1
        addiu $s5, $s5, 16
    coprocessor_false:
        bc2t coprocessor_true
        addiu $s6, $s6, 1
        addiu $s6, $s6, 16
    coprocessor_true:
        nop
    """, {0x4000: 0x2222_2222, 0x4004: 0x3333_3333})
    assert exception_log(memory) == []
    assert [dumped_register(memory, register) for register in (16, 17, 18)] == [0x1111_1111, 0x1111_1111, 0x2222_2222]
    assert dumped_register(memory, 19) == 0x2222_2223
    assert memory.read(0x4008, 4) == 0x3333_3333
    assert dumped_register(memory, 23) == 0x5555_5556
    assert [dumped_register(memory, register) for register in (21, 22)] == [1, 17]


@cocotb.test(skip=not HAS_COP2)
async def coprocessor2_unusable(dut: DUT) -> None:
    memory = await check_program(dut, """
        mtc2 $t1, $3
        ctc2 $t1, $3
        mfc2 $s0, $3
        cfc2 $s1, $3
        lwc2 $4, 0x4000($0)
        swc2 $5, 0x4008($0)
        cop2 0x7fff
        bc2f unusable_target
        nop
    unusable_target:
        .word 0x48200000
        li $t0, 0x40400000
        mtc0 $t0, $12
        mfc2 $s2, $0
    """, {0x4008: 0x5555_5555})
    log = exception_log(memory)
    codes = [(entry["cause"] >> 2 & 31, entry["cause"] >> 28 & 3) for entry in log]
    assert codes == [(11, 2)] * 8 + [(10, 0)], codes
    assert memory.read(0x4008, 4) == 0x5555_5555
    assert [address for address, _, _ in memory.transactions if address in (0x4000, 0x4008)] == []


@cocotb.test(skip=not HAS_COP2)
async def interrupted_coprocessor2_command(dut: DUT) -> None:
    command = cop2_command_word(1, 2, 3, 2)
    memory = await check_program(dut, f"""
        li $t0, {COP2_ENABLED_STATUS}
        mtc0 $t0, $12
        li $t1, 5
        mtc2 $t1, $2
        li $t1, 0x100
        mtc0 $t1, $13
    interrupted:
        cop2 {command}
        mfc2 $s0, $1
        li $t0, {COP2_ENABLED_STATUS & ~(1 << 30)}
        mtc0 $t0, $12
        mtc0 $t1, $13
        cop2 {command}
        la $s1, interrupted
    """)
    log = exception_log(memory)
    assert [entry["cause"] >> 2 & 31 for entry in log] == [0, 0, 11]
    assert log[0]["exception_program_counter"] == dumped_register(memory, 17)
    assert dumped_register(memory, 16) == 2 * (5 + 1)


def random_coprocessor2_program(randomizer: random.Random, length: int) -> tuple[str, dict[int, int]]:
    def random_register() -> str:
        return f"${randomizer.choice(PROGRAM_REGISTERS)}"

    def coprocessor_register() -> str:
        return f"${randomizer.randrange(32)}"

    def data_address(alignment: int = 4) -> int:
        return DATA_BASE + randomizer.randrange(0, 0x400, alignment)

    def coprocessor_operation() -> str:
        kind = randomizer.randrange(8)
        if kind < 4:
            mnemonic = ("mtc2", "ctc2", "mfc2", "cfc2")[kind]
            return f"{mnemonic} {random_register()}, {coprocessor_register()}"
        if kind < 6:
            return f"{randomizer.choice(['lwc2', 'swc2'])} {coprocessor_register()}, {data_address()}($0)"
        return f"cop2 {randomizer.getrandbits(25)}"

    def general_operation() -> str:
        kind = randomizer.randrange(3)
        if kind == 0:
            return f"addu {random_register()}, {random_register()}, {random_register()}"
        if kind == 1:
            return f"lw {random_register()}, {data_address()}($0)"
        return f"sw {random_register()}, {data_address()}($0)"

    status = random_register()
    lines = [f"li ${register}, {randomizer.getrandbits(32)}" for register in PROGRAM_REGISTERS]
    lines += [f"li {status}, {COP2_ENABLED_STATUS}", f"mtc0 {status}, $12"]
    label = 0
    while len(lines) < length:
        kind = randomizer.randrange(12)
        if kind < 6:
            lines.append(coprocessor_operation())
        elif kind < 8:
            lines.append(general_operation())
        elif kind == 8:
            target = f"skip{label}"
            label += 1
            lines += [f"{randomizer.choice(['bc2f', 'bc2t'])} {target}", coprocessor_operation(),
                      coprocessor_operation(), f"{target}: {general_operation()}"]
        elif kind == 9:
            lines += [f"li {status}, 0x100", f"mtc0 {status}, $13", f"cop2 {randomizer.getrandbits(25)}"]
        elif kind == 10:
            mnemonic = randomizer.choice(["lwc2", "swc2"])
            address = randomizer.choice([data_address(2) | 2, -0x4000 + randomizer.randrange(0, 0x400, 4)])
            lines.append(f"{mnemonic} {coprocessor_register()}, {address}($0)")
        else:
            lines += [f"li {status}, {COP2_ENABLED_STATUS & ~(1 << 30)}", f"mtc0 {status}, $12",
                      coprocessor_operation(), f"li {status}, {COP2_ENABLED_STATUS}", f"mtc0 {status}, $12"]
    data = {DATA_BASE + 4 * i: randomizer.getrandbits(32) for i in range(0x100)}
    return "\n".join(lines), data


@cocotb.test(skip=not HAS_COP2)
async def random_coprocessor2_programs(dut: DUT) -> None:
    randomizer = random.Random(0x2011 + WAIT_STATES)
    for _ in range(12):
        program, data = random_coprocessor2_program(randomizer, 300)
        await check_program(dut, program, data)


@cocotb.test(skip=FORWARDS_ISOLATED_ACCESSES)
async def isolated_cache(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $s0, 0x00410000
        li $s1, 0x00400000
        li $s2, 0x89abcdef
        lui $s3, 0x8000
        lui $s4, 0x8800
        sw $s2, 0x4000($0)
        mtc0 $s0, $12
        sw $s1, 0x4000($0)
        sh $s1, 0x4004($0)
        sb $s1, 0x4009($0)
        swl $s1, 0x4001($0)
        swr $s1, 0x4002($0)
        sw $s1, 0x4000($s3)
        mfc0 $t0, $12
        lw $t1, 0x4000($0)
        addiu $t1, $t1, 1
        move $t2, $s2
        lwl $t2, 0x4001($0)
        move $t3, $s2
        lwr $t3, 0x4001($0)
        lb $t4, 0x4000($s3)
        mfc0 $t5, $12
        lw $t6, 0($s4)
        sw $t6, 0($s4)
        lw $t7, 0x4000($0)
        mtc0 $s1, $12
        lw $t8, 0x4000($0)
        mfc0 $t9, $12
        li $s0, 0x00430000
        mtc0 $s0, $12
        sw $s1, 0x4000($0)
        mfc0 $s5, $12
        mtc0 $s1, $12
        li $s0, 0x00420000
        mtc0 $s0, $12
        sw $s2, 0x4010($0)
        lw $s6, 0x4010($0)
        mfc0 $s7, $12
        mtc0 $s1, $12
    """)
    assert exception_log(memory) == []
    assert memory.read(0x4000, 4) == memory.read(0x4010, 4) == 0x89AB_CDEF
    assert dumped_register(memory, 8) == 0x0041_0000
    assert dumped_register(memory, 9) == 1
    assert dumped_register(memory, 13) == 0x0049_0000
    assert dumped_register(memory, 24) == 0x89AB_CDEF
    assert dumped_register(memory, 25) == 0x0040_0000
    assert dumped_register(memory, 21) == 0x0043_0000
    assert dumped_register(memory, 22) == 0x89AB_CDEF
    assert dumped_register(memory, 23) == 0x0042_0000


@cocotb.test(skip=not FORWARDS_ISOLATED_ACCESSES)
async def isolated_accesses_reach_bus(dut: DUT) -> None:
    memory = build_memory("""
        li $s0, 0x00410000
        li $s1, 0x00400000
        li $s2, 0x89abcdef
        sw $s2, 0x4000($0)
        mtc0 $s0, $12
        sw $s1, 0x4000($0)
        sb $s2, 0x4005($0)
        lw $t0, 0x4000($0)
        lw $t1, 0x4004($0)
        lw $t2, 0x4008($0)
        mfc0 $t3, $12
        mtc0 $s1, $12
        lw $t4, 0x4000($0)
    """, {})
    await compare_with_reference(dut, memory)
    assert memory.isolated_cache is not None
    assert exception_log(memory) == []
    assert memory.read(0x4000, 4) == 0x89AB_CDEF
    assert memory.isolated_cache.read(0x4000, 4) == 0x0040_0000
    assert memory.isolated_cache.read(0x4005, 1) == 0xEF
    assert [address for address, _, _ in memory.isolated_cache.transactions] == [0x4000, 0x4005, 0x4000, 0x4004, 0x4008]
    assert [dumped_register(memory, register) for register in range(8, 13)] == [
        0x0040_0000, 0xEF << (16 if BIG_ENDIAN else 8), 0, 0x0049_0000, 0x89AB_CDEF
    ]


@cocotb.test()
async def isolated_accesses_still_check_addresses(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $s0, 0x00410000
        li $s1, 0x00400000
        mtc0 $s0, $12
        lw $t0, 0x4001($0)
        mfc0 $t1, $13
        mfc0 $t2, $12
        sw $t0, 0x3000($0)
        mfc0 $t3, $13
        mtc0 $s1, $12
    """)
    address_error_cause = 4 << 2 | CAUSE_WORD_ADDRESS_ERROR_COPROCESSOR
    assert dumped_register(memory, 9) == address_error_cause
    assert dumped_register(memory, 10) == 0x0049_0000
    assert dumped_register(memory, 11) == (1 << 2 if HAS_TLB else address_error_cause)


@cocotb.test()
async def delay_slot_exceptions_record_branch(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $t0, 0x7fffffff
        la $s2, first_target
        beq $0, $0, first_target
        add $t1, $t0, $t0
    first_target:
        mfc0 $s0, $6
        mfc0 $s1, $13
        bne $0, $0, never_taken
        add $t1, $t0, $t0
    never_taken:
        mfc0 $s3, $6
        mfc0 $s4, $13
        la $s5, bus_error_target
        lui $t3, 0x8800
        j bus_error_target
        lw $t4, 0($t3)
    bus_error_target:
        mfc0 $s6, $6
        mfc0 $s7, $13
        nop
    """)
    first_target = 0 if HAS_TLB else dumped_register(memory, 18)
    assert [dumped_register(memory, register) for register in (16, 17, 19, 20, 22, 23)] == [
        first_target,
        1 << 31 | CAUSE_BRANCH_TAKEN | 12 << 2,
        first_target,
        1 << 31 | 12 << 2,
        0 if HAS_TLB else dumped_register(memory, 21),
        1 << 31 | CAUSE_BRANCH_TAKEN | 7 << 2,
    ]


@cocotb.test(skip=HAS_TLB)
async def debug_breakpoints(dut: DUT) -> None:
    program_counter_trap = DEBUG_ENABLE | DEBUG_PROGRAM_COUNTER_ENABLE | DEBUG_KERNEL_ENABLE | DEBUG_TRAP_ENABLE
    read_trap = DEBUG_ENABLE | DEBUG_DATA_ADDRESS_ENABLE | DEBUG_DATA_READ_ENABLE | DEBUG_KERNEL_ENABLE | DEBUG_TRAP_ENABLE
    write_record = DEBUG_ENABLE | DEBUG_DATA_ADDRESS_ENABLE | DEBUG_DATA_WRITE_ENABLE | DEBUG_KERNEL_ENABLE
    memory = build_memory(f"""
        la $s5, program_counter_break
        la $s6, data_break
        mtc0 $s5, $3
        li $t2, -1
        mtc0 $t2, $11
        li $t3, {program_counter_trap}
        mtc0 $t3, $7
    program_counter_break:
        addiu $s0, $s0, 1
        addiu $s1, $s1, 1
        li $t2, 0x4000
        mtc0 $t2, $5
        li $t2, -4
        mtc0 $t2, $9
        li $t3, {read_trap}
        mtc0 $t3, $7
        sw $t3, 0x4000($0)
    data_break:
        lw $s2, 0x4000($0)
        li $t3, {write_record}
        mtc0 $t3, $7
        sw $t3, 0x4000($0)
        mfc0 $s3, $7
        mtc0 $0, $7
        mtc0 $0, $12
        la $t1, boot_vectors_off
        mtc0 $t1, $3
        li $t3, {program_counter_trap}
        mtc0 $t3, $7
    boot_vectors_off:
        addiu $s4, $s4, 1
        li $t4, 0x00400000
        mtc0 $t4, $12
        nop
    """, {})
    memory.load_words(0x40, assemble("""
        mtc0 $0, $7
        addiu $s7, $s7, 1
        mfc0 $k0, $14
        nop
        addiu $k0, $k0, 4
        jr $k0
        rfe
    """, 0x8000_0040))
    await compare_with_reference(dut, memory)
    log = exception_log(memory)
    assert [entry["cause"] for entry in log] == [9 << 2, 9 << 2]
    assert [entry["exception_program_counter"] for entry in log] == [
        dumped_register(memory, 21), dumped_register(memory, 22)
    ]
    assert memory.read(DEBUG_LOG, 4) == 8
    assert [memory.read(DEBUG_LOG + 4 * entry, 4) for entry in (1, 2)] == [
        program_counter_trap | DEBUG_ANY_BREAK | DEBUG_PROGRAM_COUNTER_BREAK,
        read_trap | DEBUG_ANY_BREAK | DEBUG_DATA_ADDRESS_BREAK | DEBUG_DATA_READ_BREAK,
    ]
    assert memory.read(0x4000, 4) == write_record
    assert [dumped_register(memory, register) for register in (16, 17, 18, 19, 20, 23)] == [
        0, 1, 0, write_record | DEBUG_ANY_BREAK | DEBUG_DATA_ADDRESS_BREAK | DEBUG_DATA_WRITE_BREAK, 0, 1
    ]


@cocotb.test()
async def status_diagnostic_bits(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $s0, 0x0ffe0000
        li $s1, 0x00400000
        mtc0 $s0, $12
        mfc0 $s2, $12
        mtc0 $s1, $12
        mfc0 $s3, $12
    """)
    assert dumped_register(memory, 18) == 0x004E_0000
    assert dumped_register(memory, 19) == 0x0040_0000


@cocotb.test()
async def data_bus_errors(dut: DUT) -> None:
    memory = await check_program(dut, """
        lui $s0, 0x8800
        li $s1, 0x1234
        li $s2, 0x7fffffff
        lw $t9, 1($0)
        li $t0, 0x55
        lw $t0, 0($s0)
        addiu $t1, $t0, 1
        lw $t2, 4($s0)
        sw $s1, 0x4000($0)
        sw $s1, 8($s0)
        sw $s1, 0x4004($0)
        lb $t3, 0($s0)
        mult $s1, $s1
        sb $s1, 3($s0)
        mtc0 $s1, $14
        lw $t4, 0($s0)
        add $t5, $s2, $s2
        lw $t4, 0($s0)
        lw $t5, 4($s0)
        lw $t4, 0($s0)
        bne $t4, $0, not_taken
        addiu $t6, $t6, 1
    not_taken:
        beq $0, $0, taken
        lw $t7, 0($s0)
        addiu $t7, $t7, 100
    taken:
        bne $0, $0, taken
        sw $t7, 0($s0)
        addiu $t8, $t8, 1
        lw $s3, -0x4000($0)
        sw $s3, -0x3ffc($0)
    """)
    log = exception_log(memory)
    codes = [entry["cause"] >> 2 & 31 for entry in log]
    assert codes == [4, 7, 7, 7, 7, 7, 7, 12, 7, 7, 7, 7, 7, 7, 7], codes
    assert {entry["bad_virtual_address"] for entry in log} == {1}
    assert [entry["cause"] >> 31 for entry in log] == [0] * 11 + [1, 1, 0, 0]
    assert dumped_register(memory, 8) == 0x55 and dumped_register(memory, 9) == 0x56
    assert memory.read(0x4000, 4) == memory.read(0x4004, 4) == 0x1234


@cocotb.test()
async def data_bus_error_cancels_branch_target(dut: DUT) -> None:
    memory = await check_program(dut, """
        lui $s0, 0x8800
        li $s1, 3
        li $s2, 5
        mult $s1, $s2
        mflo $t0
        beq $0, $0, target
        lw $t1, 0($s0)
        b done
        nop
    target:
        mult $s2, $s2
    done:
        mflo $t2
    """)
    log = exception_log(memory)
    assert [entry["cause"] for entry in log] == [0x8000_0000 | CAUSE_BRANCH_TAKEN | 7 << 2]
    assert dumped_register(memory, 10) == 15


@cocotb.test()
async def instruction_bus_errors(dut: DUT) -> None:
    memory = await check_program(dut, """
        lw $t9, 1($0)
        lui $s0, 0x8800
        jalr $s0
        addiu $s1, $s1, 1
        li $s0, 0xffffc010
        jalr $s0
        addiu $s1, $s1, 1
        lui $s0, 0x8c00
        addiu $s0, $s0, -4
        jalr $s0
        addiu $s1, $s1, 1
    """)
    log = exception_log(memory)
    assert [entry["cause"] >> 2 & 31 for entry in log] == [4, 6, 6, 6]
    assert [entry["exception_program_counter"] for entry in log][1:] == [0x8800_0000, 0xFFFF_C010, 0x8BFF_FFFC]
    assert {entry["bad_virtual_address"] for entry in log} == {1}
    assert dumped_register(memory, 17) == 3


@cocotb.test()
async def data_bus_error_before_interrupt(dut: DUT) -> None:
    memory = await check_program(dut, """
        li $t0, 0x00400101
        mtc0 $t0, $12
        lui $s0, 0x8800
        li $t1, 0x100
        lw $t2, 0($s0)
        mtc0 $t1, $13
        addiu $s1, $0, 2
    """)
    log = exception_log(memory)
    assert [entry["cause"] >> 2 & 31 for entry in log] == [7, 0]
    assert dumped_register(memory, 17) == 2


TLB_SHUTDOWN_HALT = f"sw $0, {HALT_ADDRESS}($s7)\nhalt: b halt\nnop"


def tlb_shutdown_memory(program: str, first_index: int = 9, second_index: int = 54) -> Memory:
    log_exception = """
        mfc0 $k0, $13
        sw $k0, 0($s6)
        mfc0 $k0, $14
        sw $k0, 4($s6)
        mfc0 $k0, $8
        sw $k0, 8($s6)
        mfc0 $k0, $12
        sw $k0, 12($s6)
        addiu $s6, $s6, 20
        jr $ra
        rfe
    """
    source = f"""
        j boot
        nop
        .org {RESET_VECTOR + 0x100}
        sw $s7, 16($s6)
        {log_exception}
        .org {RESET_VECTOR + 0x180}
        {log_exception}
    boot:
        lui $s7, 0x8000
        ori $s6, $s7, {EXCEPTION_LOG}
        move $t3, $0
        li $t1, 64
        lui $t2, 0xc000
    clear_tlb:
        sll $t0, $t3, 8
        mtc0 $t0, $0
        sll $t0, $t3, 12
        addu $t0, $t0, $t2
        mtc0 $t0, $10
        mtc0 $0, $2
        tlbwi
        addiu $t3, $t3, 1
        bne $t3, $t1, clear_tlb
        nop
        li $t0, 0x4700
        mtc0 $t0, $2
        li $t0, 0x4000
        mtc0 $t0, $10
        li $t0, {first_index << 8}
        mtc0 $t0, $0
        tlbwi
        li $t0, {second_index << 8}
        mtc0 $t0, $0
        tlbwi
        li $t0, 0x5000
        mtc0 $t0, $10
        li $t0, 0x100
        mtc0 $t0, $0
        tlbwi
        mtc0 $0, $10
        mfc0 $s0, $12
        {program}
        {TLB_SHUTDOWN_HALT}
    """
    memory = new_memory()
    memory.load_words(physical_address(RESET_VECTOR), assemble(source, RESET_VECTOR))
    memory.write(0x4000, 4, 0x1234_5678)
    return memory


def tlb_shutdown_log(memory: Memory, count: int) -> list[list[int]]:
    return [[memory.read(EXCEPTION_LOG + 20 * entry + 4 * offset, 4) for offset in range(5)] for entry in range(count)]


@cocotb.test(skip=not HAS_TLB)
async def data_access_shuts_down_tlb(dut: DUT) -> None:
    program = """
        sw $s0, 0x4900($s7)
        lw $t1, 0x5000($0)
        sw $t1, 0x4904($s7)
        la $ra, after_access
        {access}
        nop
    after_access:
        mfc0 $s1, $12
        sw $s1, 0x4908($s7)
        la $ra, after_second
        lw $t2, 0x5000($0)
        nop
    after_second:
        lui $t3, 0x0040
        mtc0 $t3, $12
        mfc0 $s2, $12
        sw $s2, 0x490c($s7)
        li $t0, 0x5000
        mtc0 $t0, $10
        tlbp
        mfc0 $t4, $0
        sw $t4, 0x4910($s7)
        sw $t1, 0x4914($s7)
    """
    for access, code in (("lw $t1, 0x4010($0)", 2), ("sw $t1, 0x4010($0)", 3)):
        memory = await compare_with_reference(dut, tlb_shutdown_memory(program.format(access=access)))
        first, second = tlb_shutdown_log(memory, 2)
        assert first[0] == code << 2 and first[2:] == [0x4010, 0x0060_0000, 0x8000_0000], [hex(word) for word in first]
        assert second[0] == 2 << 2 and second[2:] == [0x5000, 0x0060_0000, 0x8000_0000], [hex(word) for word in second]
        stored = [memory.read(0x4900 + 4 * offset, 4) for offset in range(6)]
        assert stored == [0x0040_0000, 0x1234_5678, 0x0060_0000, 0x0060_0000, 0x8000_0100, 0x1234_5678], [
            hex(word) for word in stored
        ]
        assert memory.read(0x4010, 4) == 0


@cocotb.test(skip=not HAS_TLB)
async def fetch_shuts_down_tlb(dut: DUT) -> None:
    memory = await compare_with_reference(dut, tlb_shutdown_memory("""
        li $t0, 0x4000
        jalr $t0
        nop
        mfc0 $s1, $12
        sw $s1, 0x4900($s7)
        li $t0, 0x5000
        jalr $t0
        nop
    """))
    for entry, address in zip(tlb_shutdown_log(memory, 2), (0x4000, 0x5000), strict=True):
        assert entry == [2 << 2, address, address, 0x0060_0000, 0x8000_0000], [hex(word) for word in entry]
    assert memory.read(0x4900, 4) == 0x0060_0000


@cocotb.test(skip=not HAS_TLB)
async def probe_shuts_down_tlb(dut: DUT) -> None:
    for first_index, second_index in [(8, 9), (8, 10), (8, 12), (8, 24), (16, 48), (0, 8), (62, 63), (9, 54)]:
        memory = await compare_with_reference(dut, tlb_shutdown_memory("""
            li $t0, 0x4000
            mtc0 $t0, $10
            mfc0 $s1, $12
            sw $s1, 0x4900($s7)
            tlbp
            mfc0 $s1, $12
            sw $s1, 0x4904($s7)
            mfc0 $s2, $0
            sw $s2, 0x4908($s7)
        """, first_index, second_index))
        stored = [memory.read(0x4900 + 4 * offset, 4) for offset in range(3)]
        assert stored == [0x0040_0000, 0x0060_0000, 0x8000_0100], [hex(word) for word in stored]


def request_flags(requests: list[BusRequest], kind: str, addresses: range) -> set[int]:
    return {cacheable for seen, address, cacheable in requests if seen == kind and address in addresses}


def subroutine_fetch_addresses(requests: list[BusRequest]) -> set[int]:
    return {address for seen, address, _ in requests if seen == "instruction" and address not in KSEG1_CODE}


def subroutine_memory(program: str, subroutines: dict[int, str], code_base: int = KERNEL_CODE_BASE) -> Memory:
    memory = build_memory(program, {}, code_base)
    for address, source in subroutines.items():
        memory.load_words(address, assemble(source, 0))
    return memory


@cocotb.test(skip=WAIT_STATES or not HAS_TLB)
async def instruction_translation_stalls(dut: DUT) -> None:
    async def cycles(iterations: int, mapped: bool, callees: tuple[int, ...]) -> int:
        segment = 0 if mapped else 0x8000
        calls = "\n".join(f"ori $t9, $s1, {address:#x}\njalr $t9\nnop" for address in callees)
        memory = subroutine_memory(f"""
            lui $s1, {segment:#x}
            addiu $s0, $0, {iterations}
        loop:
            {calls}
            addiu $s0, $s0, -1
            bne $s0, $0, loop
            nop
        """, dict.fromkeys(callees, "jr $ra\naddiu $s2, $s2, 1"), segment << 16 | 0x6000)
        elapsed = await run_dut(dut, memory)
        assert exception_log(memory) == []
        assert dumped_register(memory, 18) == iterations * len(callees)
        return elapsed

    for callees, first_stalls, stalls_per_iteration in (
        ((0x6C00,), 1, 0),
        ((0x4800,), 2, 0),
        ((0x4800, 0x5800), 1, 2),
    ):
        for iterations in (1, 6):
            stalls = await cycles(iterations, True, callees) - await cycles(iterations, False, callees)
            expected = first_stalls + stalls_per_iteration * iterations
            assert stalls == expected, f"{callees}, {iterations} iterations: {stalls} stalls, expected {expected}"


@cocotb.test(skip=not HAS_TLB)
async def remembered_instruction_translations_are_replaced(dut: DUT) -> None:
    page = 0x0002_0000
    call = f"li $t9, {page:#x}\njalr $t9\nnop"

    def write_entry(index: int, entry_high: int, entry_low: int) -> str:
        return (
            f"li $t0, {index << 8}\nmtc0 $t0, $0\nli $t0, {entry_high:#x}\nmtc0 $t0, $10\n"
            f"li $t0, {entry_low:#x}\nmtc0 $t0, $2\ntlbwi"
        )

    subroutines = {
        0x0004_1000: "jr $ra\naddiu $s0, $s0, 1",
        0x0004_2000: "jr $ra\naddiu $s0, $s0, 0x10",
        0x0004_3000: "jr $ra\naddiu $s0, $s0, 0x100",
    }
    memory = await compare_with_reference(dut, subroutine_memory(f"""
        {write_entry(8, page, 0x0004_1200)}
        {call}
        {call}
        li $t0, 0x00042200
        mtc0 $t0, $2
        tlbwi
        {call}
        {write_entry(9, page | 5 << 6, 0x0004_3200)}
        {call}
        li $t0, {page:#x}
        mtc0 $t0, $10
        {call}
        tlbr
        {call}
        {write_entry(9, page | 5 << 6, 0x0004_3000)}
        {call}
        mtc0 $0, $10
        {call}
    """, subroutines))
    assert dumped_register(memory, 16) == 0x232, hex(dumped_register(memory, 16))
    log = exception_log(memory)
    assert [(entry["cause"], entry["bad_virtual_address"]) for entry in log] == [(2 << 2, page)], log


@cocotb.test(skip=not HAS_TLB)
async def tlb_shutdown_discards_remembered_instruction_translation(dut: DUT) -> None:
    memory = tlb_shutdown_memory("""
        li $t0, 0x5000
        jalr $t0
        nop
        li $t1, 0x4000
        mtc0 $t1, $10
        li $t0, 0x5000
        jalr $t0
        nop
        tlbp
        nop
        nop
        jalr $t0
        nop
        sw $s1, 0x4900($s7)
    """)
    memory.load_words(0x4000, assemble("jr $ra\naddiu $s1, $s1, 1", 0))
    await compare_with_reference(dut, memory)
    assert tlb_shutdown_log(memory, 1) == [[2 << 2, 0x5000, 0x5000, 0x0060_0000, 0x8000_0000]]
    assert memory.read(0x4900, 4) == 2


@cocotb.test(skip=not HAS_TLB)
async def delay_slot_on_next_page(dut: DUT) -> None:
    program = """
        la $ra, returned
        li $t9, 0x00401ff8
        jr $t9
        nop
    returned:
        addiu $s3, $s3, 1
    """
    for next_page_flags, expected_causes, expected_count in ((0x300, [], 1), (0x100, [0x8000_0008, 0x8], 0)):
        mappings = WIRED_MAPPINGS | PAGED_CODE_MAPPINGS | {10: (0x0040_2000, 0x0004_2000 | next_page_flags)}
        memory = build_memory(program, {}, mappings=mappings)
        memory.load_words(0x0004_1FF8, assemble("addiu $s0, $s0, 1\njr $ra", 0))
        memory.load_words(0x0004_2000, assemble("addiu $s1, $s1, 1", 0))
        await compare_with_reference(dut, memory)
        assert [entry["cause"] for entry in exception_log(memory)] == expected_causes
        assert [dumped_register(memory, register) for register in (16, 17, 19)] == [1, expected_count, 1]


PROGRAM_REGISTERS = [register for register in range(1, 32) if register not in (26, 27)]


def random_program(randomizer: random.Random, length: int) -> tuple[str, dict[int, int]]:
    def random_register() -> str:
        return f"${randomizer.choice(PROGRAM_REGISTERS)}"

    def arith() -> str:
        kind = randomizer.randrange(7)
        if kind == 6:
            return exceptional()
        if kind == 5:
            mnemonic = randomizer.choice(["mult", "multu", "div", "divu", "mfhi", "mflo", "mthi", "mtlo"])
            if mnemonic in ("mfhi", "mflo", "mthi", "mtlo"):
                return f"{mnemonic} {random_register()}"
            return f"{mnemonic} {random_register()}, {random_register()}"
        if kind == 0:
            mnemonic = randomizer.choice(["addu", "subu", "and", "or", "xor", "nor", "slt", "sltu", "sllv", "srlv", "srav"])
            return f"{mnemonic} {random_register()}, {random_register()}, {random_register()}"
        if kind == 1:
            mnemonic = randomizer.choice(["addiu", "slti", "sltiu", "andi", "ori", "xori"])
            return f"{mnemonic} {random_register()}, {random_register()}, {randomizer.randrange(-0x8000, 0x8000) if mnemonic in ('addiu', 'slti', 'sltiu') else randomizer.randrange(0x10000)}"
        if kind == 2:
            return f"{randomizer.choice(['sll', 'srl', 'sra'])} {random_register()}, {random_register()}, {randomizer.randrange(32)}"
        if kind == 3:
            return f"lui {random_register()}, {randomizer.randrange(0x10000)}"
        mnemonic = randomizer.choice(["lb", "lbu", "lh", "lhu", "lw", "lwl", "lwr", "sb", "sh", "sw", "swl", "swr"])
        size = {"lh": 2, "lhu": 2, "sh": 2, "lw": 4, "sw": 4}.get(mnemonic, 1)
        return f"{mnemonic} {random_register()}, {DATA_BASE + randomizer.randrange(0, 0x400, size)}($0)"

    def exceptional() -> str:
        kind = randomizer.randrange(11)
        if kind == 9:
            mnemonic = randomizer.choice(["lw", "lh", "lbu", "lwl", "lwr", "sw", "sh", "sb", "swl", "swr"])
            return f"{mnemonic} {random_register()}, {-0x4000 + randomizer.randrange(0, 0x400, 4)}($0)"
        if kind == 10:
            return isolated_accesses()
        if kind == 0:
            return f"{randomizer.choice(['add', 'sub'])} {random_register()}, {random_register()}, {random_register()}"
        if kind == 1:
            return f"addi {random_register()}, {random_register()}, {randomizer.randrange(-0x8000, 0x8000)}"
        if kind == 2:
            return randomizer.choice(["syscall", "break"])
        if kind == 3:
            return f".word {randomizer.choice([0xFC000000, 0x4C000000, 0x46000000, 0x42000003])}"
        if kind == 4:
            mnemonic = randomizer.choice(["lw", "lh", "lhu", "sw", "sh"])
            return f"{mnemonic} {random_register()}, {DATA_BASE + randomizer.randrange(1, 0x400, 2)}($0)"
        if kind == 5:
            return f"mfc0 {random_register()}, ${randomizer.choice([0, 2, 4, 8, 10, 12, 13, 14, 15])}"
        if kind == 6:
            return "rfe"
        if kind == 7:
            mnemonic = randomizer.choice(["lw", "lh", "lbu", "sw", "sh", "sb"])
            size = {"lw": 4, "sw": 4, "lh": 2, "sh": 2}.get(mnemonic, 1)
            page = randomizer.choice([0x1000, 0x2000, 0x3000, -0x8000])
            return f"{mnemonic} {random_register()}, {page + randomizer.randrange(0, 0x400, size)}($0)"
        return f"add {random_register()}, $0, {random_register()}"

    def isolated_accesses() -> str:
        status_register = random_register()
        accesses = [
            f"{randomizer.choice(['lw', 'lb', 'lwl', 'lwr', 'sw', 'sb', 'swl', 'swr'])} {random_register()}, "
            f"{randomizer.choice([DATA_BASE, -0x4000]) + randomizer.randrange(0, 0x400, 4)}($0)"
            for _ in range(randomizer.randrange(1, 5))
        ]
        return "\n".join([
            f"li {status_register}, {0x0041_0000 | randomizer.randrange(16) << 16}",
            f"mtc0 {status_register}, $12",
            *accesses,
            f"li {status_register}, {0x0040_0000}",
            f"mtc0 {status_register}, $12",
        ])

    lines = [f"li ${register}, {randomizer.getrandbits(32)}" for register in PROGRAM_REGISTERS]
    label = 0
    while len(lines) < length:
        kind = randomizer.randrange(10)
        if kind < 6:
            lines.append(arith())
        elif kind < 8:
            base = randomizer.choice(PROGRAM_REGISTERS)
            mnemonic = randomizer.choice(["lb", "lbu", "lh", "lhu", "lw", "lwl", "lwr", "sb", "sh", "sw", "swl", "swr"])
            size = {"lh": 2, "lhu": 2, "sh": 2, "lw": 4, "sw": 4}.get(mnemonic, 1)
            mask = 0x3FF & ~(size - 1)
            lines += [f"andi ${base}, {random_register()}, {mask}", f"{mnemonic} {random_register()}, {DATA_BASE}(${base})"]
        else:
            branch = randomizer.choice(["beq {rs}, {rt}", "bne {rs}, {rt}", "blez {rs}", "bgtz {rs}", "bltz {rs}",
                                 "bgez {rs}", "bltzal {rs}", "bgezal {rs}", "j", "jal"])
            target = f"skip{label}"
            text = branch.format(rs=random_register(), rt=random_register())
            lines.append(f"{text}, {target}" if branch not in ("j", "jal") else f"{text} {target}")
            lines.append(arith())
            lines += [arith() for _ in range(randomizer.randrange(4))]
            lines.append(f"{target}: {arith()}")
            label += 1
    data = {DATA_BASE + 4 * i: randomizer.getrandbits(32) for i in range(0x100)}
    return "\n".join(lines), data


@cocotb.test()
async def random_programs(dut: DUT) -> None:
    randomizer = random.Random(0x2007 + BIG_ENDIAN)
    for _ in range(12):
        program, data = random_program(randomizer, 300)
        await check_program(dut, program, data)


@cocotb.test(skip=not HAS_TLB)
async def random_programs_across_mapped_pages(dut: DUT) -> None:
    randomizer = random.Random(0x2010 + BIG_ENDIAN)
    for _ in range(12):
        program, data = random_program(randomizer, 300)
        memory = build_memory(program, data, PAGED_CODE_BASE, WIRED_MAPPINGS | PAGED_CODE_MAPPINGS)
        await compare_with_reference(dut, memory)
