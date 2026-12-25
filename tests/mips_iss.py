from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

MASK = 0xFFFF_FFFF


EXCEPTION_CODE_INTERRUPT = 0
EXCEPTION_CODE_TLB_MODIFICATION = 1
EXCEPTION_CODE_TLB_LOAD = 2
EXCEPTION_CODE_TLB_STORE = 3
EXCEPTION_CODE_ADDRESS_ERROR_LOAD = 4
EXCEPTION_CODE_ADDRESS_ERROR_STORE = 5
EXCEPTION_CODE_INSTRUCTION_BUS_ERROR = 6
EXCEPTION_CODE_DATA_BUS_ERROR = 7
EXCEPTION_CODE_SYSCALL = 8
EXCEPTION_CODE_BREAKPOINT = 9
EXCEPTION_CODE_RESERVED_INSTRUCTION = 10
EXCEPTION_CODE_COPROCESSOR_UNUSABLE = 11
EXCEPTION_CODE_OVERFLOW = 12

COP0_INDEX = 0
COP0_RANDOM = 1
COP0_ENTRY_LOW = 2
COP0_BREAKPOINT_PROGRAM_COUNTER = 3
COP0_CONTEXT = 4
COP0_BREAKPOINT_DATA_ADDRESS = 5
COP0_TARGET_ADDRESS = 6
COP0_DEBUG_CONTROL = 7
COP0_BAD_VIRTUAL_ADDRESS = 8
COP0_BREAKPOINT_DATA_ADDRESS_MASK = 9
COP0_ENTRY_HIGH = 10
COP0_BREAKPOINT_PROGRAM_COUNTER_MASK = 11
COP0_STATUS = 12
COP0_CAUSE = 13
COP0_EXCEPTION_PROGRAM_COUNTER = 14
COP0_PROCESSOR_ID = 15

STATUS_WRITABLE_BITS = 0xF04F_FF3F
STATUS_CACHE_ISOLATED = 1 << 16
STATUS_CACHE_MISS = 1 << 19
STATUS_TLB_SHUTDOWN = 1 << 21
STATUS_AT_RESET = 0x0040_0000
GENERAL_EXCEPTION_VECTOR = 0x8000_0080
BOOT_EXCEPTION_VECTOR = 0xBFC0_0180
USER_TLB_MISS_VECTOR = 0x8000_0000
BOOT_USER_TLB_MISS_VECTOR = 0xBFC0_0100
DEBUG_EXCEPTION_VECTOR = 0x8000_0040
BOOT_DEBUG_EXCEPTION_VECTOR = 0xBFC0_0140
DEBUG_CONTROL_WRITABLE_BITS = 0xFF80_303F
DEBUG_ANY_BREAK = 1 << 0
DEBUG_PROGRAM_COUNTER_BREAK = 1 << 1
DEBUG_DATA_ADDRESS_BREAK = 1 << 2
DEBUG_DATA_READ_BREAK = 1 << 3
DEBUG_DATA_WRITE_BREAK = 1 << 4
DEBUG_ENABLE = 1 << 23
DEBUG_PROGRAM_COUNTER_ENABLE = 1 << 24
DEBUG_DATA_ADDRESS_ENABLE = 1 << 25
DEBUG_DATA_READ_ENABLE = 1 << 26
DEBUG_DATA_WRITE_ENABLE = 1 << 27
DEBUG_KERNEL_ENABLE = 1 << 29
DEBUG_USER_ENABLE = 1 << 30
DEBUG_TRAP_ENABLE = 1 << 31
TLB_EXCEPTION_CODES = {EXCEPTION_CODE_TLB_MODIFICATION, EXCEPTION_CODE_TLB_LOAD, EXCEPTION_CODE_TLB_STORE}
PROCESSOR_ID = 0x0000_0100
PLAYSTATION_PROCESSOR_ID = 0x0000_0002
COPROCESSOR_OPCODES = {0x11, 0x12, 0x13, 0x31, 0x32, 0x33, 0x39, 0x3A, 0x3B}
PLAYSTATION_COPROCESSOR_OPCODES = COPROCESSOR_OPCODES | {0x30, 0x38}
TLB_REGISTERS = {COP0_INDEX, COP0_RANDOM, COP0_ENTRY_LOW, COP0_CONTEXT, COP0_ENTRY_HIGH}

ENTRY_HIGH_WRITABLE_BITS = 0xFFFF_FFC0
ENTRY_LOW_WRITABLE_BITS = 0xFFFF_FF00
TLB_ENTRY_COUNT = 64
FIRST_RANDOM_INDEX = 63
LAST_RANDOM_INDEX = 8
TLBR, TLBWI, TLBWR, TLBP, RFE = 0x01, 0x02, 0x06, 0x08, 0x10


class Profile(Enum):
    R2000 = "r2000"
    PLAYSTATION = "playstation"


COP2_COMMAND_MASK = 0x1FF_FFFF


@dataclass
class Coprocessor2:
    registers: list[int] = field(default_factory=lambda: [0] * 64)
    commands: list[int] = field(default_factory=list)

    def read(self, index: int) -> int:
        return self.registers[index]

    def write(self, index: int, value: int) -> None:
        self.registers[index] = value & MASK

    def command(self, command: int) -> None:
        self.commands.append(command)
        destination, source, control = command & 31, command >> 5 & 31, 32 + (command >> 10 & 31)
        self.registers[destination] = (
            self.registers[destination] + self.registers[source] + self.registers[control] + 1
        ) & MASK

    @staticmethod
    def busy_cycles(command: int) -> int:
        return command >> 15 & 15


class Trap(Exception):
    def __init__(
        self, code: int, bad_address: int | None = None, coprocessor: int = 0, refill: bool = False, debug: bool = False
    ) -> None:
        super().__init__(code)
        self.code = code
        self.bad_address = bad_address
        self.coprocessor = coprocessor
        self.refill = refill
        self.debug = debug


def signed32(value: int) -> int:
    return value - (1 << 32) if value & 0x8000_0000 else value


def sign_extend(value: int, bits: int) -> int:
    return (value - (1 << bits) if value >> (bits - 1) & 1 else value) & MASK


MULTIPLY_DIVIDE_FUNCTION_CODES = {0x18: "mult", 0x19: "multu", 0x1A: "div", 0x1B: "divu"}


def multiply_divide(mnemonic: str, rs_value: int, rt_value: int) -> tuple[int, int]:
    if mnemonic in ("mult", "multu"):
        product = signed32(rs_value) * signed32(rt_value) if mnemonic == "mult" else rs_value * rt_value
        product &= (1 << 64) - 1
        return product >> 32, product & MASK
    if mnemonic == "divu":
        if rt_value == 0:
            return rs_value, MASK
        return rs_value % rt_value, rs_value // rt_value
    dividend, divisor = signed32(rs_value), signed32(rt_value)
    if divisor == 0:
        quotient = 1 if dividend < 0 else -1
        remainder = dividend
    else:
        quotient = abs(dividend) // abs(divisor)
        if (dividend < 0) != (divisor < 0):
            quotient = -quotient
        remainder = dividend - quotient * divisor
    return remainder & MASK, quotient & MASK


@dataclass
class Memory:
    big_endian: bool
    bytes_: dict[int, int] = field(default_factory=dict)
    bus_error_regions: tuple[range, ...] = ()
    isolated_cache: Memory | None = None
    # Physical address, write lanes (zero for reads), and active write data.
    transactions: list[tuple[int, int, int]] = field(default_factory=list)

    def record_request(self, address: int, enables: int = 0, data: int = 0) -> None:
        mask = sum(0xFF << (8 * lane) for lane in range(4) if enables & (1 << lane))
        self.transactions.append((address, enables, data & mask))

    def bus_error(self, address: int) -> bool:
        return any(address in region for region in self.bus_error_regions)

    def lane_of(self, offset: int) -> int:
        return 3 - offset if self.big_endian else offset

    def load_words(self, address: int, words: list[int]) -> None:
        for i, word in enumerate(words):
            self.write(address + 4 * i, 4, word)

    def read_byte(self, address: int) -> int:
        return self.bytes_.get(address & MASK, 0)

    def read(self, address: int, size: int) -> int:
        chunk = [self.read_byte(address + i) for i in range(size)]
        return int.from_bytes(bytes(chunk), "big" if self.big_endian else "little")

    def write(self, address: int, size: int, value: int) -> None:
        chunk = (value & ((1 << 8 * size) - 1)).to_bytes(size, "big" if self.big_endian else "little")
        for i, byte in enumerate(chunk):
            self.bytes_[(address + i) & MASK] = byte

    def bus_read(self, address: int) -> int:
        base = address & ~3
        return sum(self.read_byte(base + offset) << 8 * self.lane_of(offset) for offset in range(4))

    def bus_write(self, address: int, enables: int, data: int) -> None:
        base = address & ~3
        for offset in range(4):
            lane = self.lane_of(offset)
            if enables >> lane & 1:
                self.bytes_[(base + offset) & MASK] = data >> 8 * lane & 0xFF

    def nonzero(self) -> dict[int, int]:
        return {address: byte for address, byte in self.bytes_.items() if byte}


@dataclass
class Machine:
    memory: Memory
    pc: int
    halt_address: int
    profile: Profile = Profile.R2000
    registers: list[int] = field(default_factory=lambda: [0] * 32)
    hi: int = 0
    lo: int = 0
    next_pc: int = 0
    halted: bool = False
    retired: int = 0
    status: int = STATUS_AT_RESET
    software_interrupts: int = 0
    exception_code: int = 0
    branch_delay: bool = False
    branch_taken: bool = False
    target_address: int = 0
    breakpoint_program_counter: int = 0
    breakpoint_program_counter_mask: int = 0
    breakpoint_data_address: int = 0
    breakpoint_data_address_mask: int = 0
    debug_control: int = 0
    breakpoint_hits: int = 0
    exception_coprocessor: int = 0
    exception_program_counter: int = 0
    bad_virtual_address: int = 0
    previous_was_control_transfer: bool = False
    previous_branch_taken: bool = False
    exceptions_taken: int = 0
    index: int = 0
    probe_failure: bool = False
    random_index: int = FIRST_RANDOM_INDEX
    entry_high: int = 0
    entry_low: int = 0
    page_table_base: int = 0
    bad_virtual_page_number: int = 0
    tlb: list[tuple[int, int]] = field(default_factory=lambda: [(0, 0)] * TLB_ENTRY_COUNT)
    coprocessor2: Coprocessor2 = field(default_factory=Coprocessor2)
    executing_opcode: int = 0
    pending_load: tuple[int, int] | None = None
    load_delay_old_value: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        self.next_pc = self.pc + 4

    def set(self, register: int, value: int) -> None:
        if register:
            self.registers[register] = value & MASK

    def set_delayed(self, register: int, value: int) -> None:
        if self.profile is Profile.PLAYSTATION and register:
            if self.load_delay_old_value is not None and self.load_delay_old_value[0] == register:
                self.registers[register] = self.load_delay_old_value[1]
            self.pending_load = (register, value & MASK)
        else:
            self.set(register, value)

    def operand(self, register: int) -> int:
        if self.load_delay_old_value is not None and self.load_delay_old_value[0] == register:
            return self.load_delay_old_value[1]
        return self.registers[register]

    def complete_pending_load(self) -> None:
        self.load_delay_old_value = None
        if self.pending_load is not None:
            register, value = self.pending_load
            self.load_delay_old_value = (register, self.registers[register])
            self.registers[register] = value
            self.pending_load = None

    def run(self, limit: int) -> None:
        while not self.halted:
            if self.retired >= limit:
                raise RuntimeError(f"no halt after {limit} instructions")
            self.step()

    @property
    def has_tlb(self) -> bool:
        return self.profile is Profile.R2000

    @property
    def user_mode(self) -> bool:
        return bool(self.status & 0b10)

    @property
    def cop0_usable(self) -> bool:
        return not self.user_mode or bool(self.status >> 28 & 1)

    @property
    def cop2_usable(self) -> bool:
        return bool(self.status >> 30 & 1)

    @property
    def cause(self) -> int:
        return (
            int(self.branch_delay) << 31
            | int(self.branch_taken) << 30
            | self.exception_coprocessor << 28
            | self.software_interrupts << 8
            | self.exception_code << 2
        )

    def interrupt_requested(self) -> bool:
        return bool(self.status & 1) and bool(self.software_interrupts << 8 & self.status & 0xFF00)

    def step(self) -> None:
        in_delay_slot = self.previous_was_control_transfer
        branch_taken = self.previous_branch_taken
        self.previous_was_control_transfer = False
        self.previous_branch_taken = False
        self.retired += 1
        self.complete_pending_load()
        self.random_index = FIRST_RANDOM_INDEX if self.random_index == LAST_RANDOM_INDEX else self.random_index - 1
        self.breakpoint_hits = 0
        try:
            if self.interrupt_requested():
                self.run_interrupted_command()
                raise Trap(EXCEPTION_CODE_INTERRUPT)
            self.check_instruction_breakpoint()
            if self.pc & 3 or (self.user_mode and self.pc & 0x8000_0000):
                raise Trap(EXCEPTION_CODE_ADDRESS_ERROR_LOAD, bad_address=self.pc)
            physical_address = self.translate(self.pc, store=False)
            if self.memory.bus_error(physical_address):
                raise Trap(EXCEPTION_CODE_INSTRUCTION_BUS_ERROR)
            word = self.memory.read(physical_address, 4)
            target = self.next_pc + 4
            jump = self.execute(word)
        except Trap as trap:
            self.take_exception(trap, in_delay_slot, branch_taken)
            return
        self.debug_control |= self.breakpoint_hits
        if jump is not None:
            target = jump
            self.previous_branch_taken = True
        self.pc, self.next_pc = self.next_pc, target

    def breakpoints_enabled(self) -> bool:
        if self.profile is not Profile.PLAYSTATION or not self.debug_control & DEBUG_ENABLE:
            return False
        return bool(self.debug_control & (DEBUG_USER_ENABLE if self.user_mode else DEBUG_KERNEL_ENABLE))

    def record_breakpoint(self, hits: int) -> None:
        self.breakpoint_hits |= hits
        if self.debug_control & DEBUG_TRAP_ENABLE:
            raise Trap(EXCEPTION_CODE_BREAKPOINT, debug=True)

    def check_instruction_breakpoint(self) -> None:
        if (
            self.breakpoints_enabled()
            and self.debug_control & DEBUG_PROGRAM_COUNTER_ENABLE
            and (self.pc ^ self.breakpoint_program_counter) & self.breakpoint_program_counter_mask == 0
        ):
            self.record_breakpoint(DEBUG_ANY_BREAK | DEBUG_PROGRAM_COUNTER_BREAK)

    def check_data_breakpoint(self, address: int, store: bool) -> None:
        if (
            self.breakpoints_enabled()
            and self.debug_control & DEBUG_DATA_ADDRESS_ENABLE
            and self.debug_control & (DEBUG_DATA_WRITE_ENABLE if store else DEBUG_DATA_READ_ENABLE)
            and (address ^ self.breakpoint_data_address) & self.breakpoint_data_address_mask == 0
        ):
            self.record_breakpoint(
                DEBUG_ANY_BREAK | DEBUG_DATA_ADDRESS_BREAK | (DEBUG_DATA_WRITE_BREAK if store else DEBUG_DATA_READ_BREAK)
            )

    def run_interrupted_command(self) -> None:
        if self.profile is not Profile.PLAYSTATION or not self.cop2_usable:
            return
        if self.pc & 3 or (self.user_mode and self.pc & 0x8000_0000):
            return
        physical_address = self.translate(self.pc, store=False)
        if self.memory.bus_error(physical_address):
            return
        word = self.memory.read(physical_address, 4)
        if word >> 25 == 0b0100101:
            self.coprocessor2.command(word & COP2_COMMAND_MASK)

    def take_exception(self, trap: Trap, in_delay_slot: bool, branch_taken: bool) -> None:
        self.exceptions_taken += 1
        self.exception_program_counter = (self.pc - 4) & MASK if in_delay_slot else self.pc
        self.exception_code = trap.code
        self.branch_delay = in_delay_slot
        if self.profile is Profile.PLAYSTATION:
            self.branch_taken = in_delay_slot and branch_taken
            if self.branch_taken:
                self.target_address = self.next_pc
        self.exception_coprocessor = trap.coprocessor
        if trap.bad_address is not None:
            self.bad_virtual_address = trap.bad_address
        if trap.code in TLB_EXCEPTION_CODES:
            self.bad_virtual_page_number = trap.bad_address >> 12 & 0x7_FFFF
            self.entry_high = self.entry_high & 0xFFF | trap.bad_address & 0xFFFF_F000
        self.status = self.status & ~0x3F | (self.status << 2) & 0x3C
        boot = bool(self.status >> 22 & 1)
        if trap.debug:
            self.debug_control |= self.breakpoint_hits
            vector = BOOT_DEBUG_EXCEPTION_VECTOR if boot else DEBUG_EXCEPTION_VECTOR
        elif trap.refill:
            vector = BOOT_USER_TLB_MISS_VECTOR if boot else USER_TLB_MISS_VECTOR
        else:
            vector = BOOT_EXCEPTION_VECTOR if boot else GENERAL_EXCEPTION_VECTOR
        self.pc, self.next_pc = vector, vector + 4
        self.previous_was_control_transfer = False
        self.previous_branch_taken = False

    def read_cop0(self, register: int) -> int:
        return {
            COP0_INDEX: int(self.probe_failure) << 31 | self.index << 8,
            COP0_RANDOM: self.random_index << 8,
            COP0_ENTRY_LOW: self.entry_low,
            COP0_CONTEXT: self.page_table_base << 21 | self.bad_virtual_page_number << 2,
            COP0_ENTRY_HIGH: self.entry_high,
            COP0_TARGET_ADDRESS: 0 if self.has_tlb else self.target_address,
            COP0_BREAKPOINT_PROGRAM_COUNTER: self.breakpoint_program_counter,
            COP0_BREAKPOINT_DATA_ADDRESS: self.breakpoint_data_address,
            COP0_DEBUG_CONTROL: self.debug_control,
            COP0_BREAKPOINT_DATA_ADDRESS_MASK: self.breakpoint_data_address_mask,
            COP0_BREAKPOINT_PROGRAM_COUNTER_MASK: self.breakpoint_program_counter_mask,
            COP0_BAD_VIRTUAL_ADDRESS: self.bad_virtual_address,
            COP0_STATUS: self.status,
            COP0_CAUSE: self.cause,
            COP0_EXCEPTION_PROGRAM_COUNTER: self.exception_program_counter,
            COP0_PROCESSOR_ID: PLAYSTATION_PROCESSOR_ID if self.profile is Profile.PLAYSTATION else PROCESSOR_ID,
        }.get(register, 0)

    def write_cop0(self, register: int, value: int) -> None:
        if register == COP0_STATUS:
            self.status = value & STATUS_WRITABLE_BITS | self.status & STATUS_TLB_SHUTDOWN
        elif register == COP0_CAUSE:
            self.software_interrupts = value >> 8 & 3
        elif register == COP0_EXCEPTION_PROGRAM_COUNTER:
            self.exception_program_counter = value
        elif not self.has_tlb:
            self.write_debug_register(register, value)
        elif register == COP0_INDEX:
            self.index = value >> 8 & 63
        elif register == COP0_ENTRY_LOW:
            self.entry_low = value & ENTRY_LOW_WRITABLE_BITS
        elif register == COP0_CONTEXT:
            self.page_table_base = value >> 21
        elif register == COP0_ENTRY_HIGH:
            self.entry_high = value & ENTRY_HIGH_WRITABLE_BITS

    def matching_entry(self, page: int) -> int | None:
        if self.status & STATUS_TLB_SHUTDOWN:
            return None
        process_id = self.entry_high >> 6 & 63
        matches = [
            position
            for position, (high, low) in enumerate(self.tlb)
            if high >> 12 == page and (low >> 8 & 1 or high >> 6 & 63 == process_id)
        ]
        if len(matches) > 1:
            self.status |= STATUS_TLB_SHUTDOWN
            return None
        return matches[0] if matches else None

    def probe(self) -> int | None:
        return self.matching_entry(self.entry_high >> 12)

    def translate(self, address: int, store: bool) -> int:
        if address >> 29 in (4, 5):
            return address & 0x1FFF_FFFF
        if not self.has_tlb:
            return address
        position = self.matching_entry(address >> 12)
        code = EXCEPTION_CODE_TLB_STORE if store else EXCEPTION_CODE_TLB_LOAD
        if position is None:
            raise Trap(code, bad_address=address, refill=not address >> 31)
        entry_low = self.tlb[position][1]
        if not entry_low >> 9 & 1:
            raise Trap(code, bad_address=address)
        if store and not entry_low >> 10 & 1:
            raise Trap(EXCEPTION_CODE_TLB_MODIFICATION, bad_address=address)
        return entry_low & 0xFFFF_F000 | address & 0xFFF

    def write_debug_register(self, register: int, value: int) -> None:
        if register == COP0_BREAKPOINT_PROGRAM_COUNTER:
            self.breakpoint_program_counter = value
        elif register == COP0_BREAKPOINT_PROGRAM_COUNTER_MASK:
            self.breakpoint_program_counter_mask = value
        elif register == COP0_BREAKPOINT_DATA_ADDRESS:
            self.breakpoint_data_address = value
        elif register == COP0_BREAKPOINT_DATA_ADDRESS_MASK:
            self.breakpoint_data_address_mask = value
        elif register == COP0_DEBUG_CONTROL:
            self.debug_control = value & DEBUG_CONTROL_WRITABLE_BITS

    def check_data_address(self, address: int, size: int, store: bool) -> None:
        self.check_data_breakpoint(address, store)
        if address % size or (self.user_mode and address & 0x8000_0000):
            code = EXCEPTION_CODE_ADDRESS_ERROR_STORE if store else EXCEPTION_CODE_ADDRESS_ERROR_LOAD
            raise Trap(code, bad_address=address, coprocessor=self.executing_opcode & 3)

    @property
    def cache_isolated(self) -> bool:
        return bool(self.status & STATUS_CACHE_ISOLATED)

    def data_memory(self) -> Memory | None:
        if not self.cache_isolated:
            return self.memory
        if self.profile is Profile.PLAYSTATION:
            assert self.memory.isolated_cache is not None
            return self.memory.isolated_cache
        return None

    def record_load(self, physical_address: int) -> None:
        target = self.data_memory()
        if target is not None:
            target.record_request(physical_address)

    def load(self, physical_address: int, size: int) -> int:
        if self.cache_isolated:
            self.status |= STATUS_CACHE_MISS
        target = self.data_memory()
        if target is None:
            return 0
        if target.bus_error(physical_address):
            raise Trap(EXCEPTION_CODE_DATA_BUS_ERROR)
        return target.read(physical_address, size)

    def cop0_instruction(self, word: int) -> None:
        rs = (word >> 21) & 31
        rt = (word >> 16) & 31
        rd = (word >> 11) & 31
        function_code = word & 63
        if word >> 25 & 1:
            if function_code not in ((TLBR, TLBWI, TLBWR, TLBP, RFE) if self.has_tlb else (RFE,)):
                raise Trap(EXCEPTION_CODE_RESERVED_INSTRUCTION)
        elif rs not in (0, 4) or (rs == 0 and not self.has_tlb and rd in TLB_REGISTERS):
            raise Trap(EXCEPTION_CODE_RESERVED_INSTRUCTION)
        elif rs == 0 and self.profile is Profile.PLAYSTATION and rd >= 16:
            self.set_delayed(rt, 0)
            return
        if not self.cop0_usable:
            raise Trap(EXCEPTION_CODE_COPROCESSOR_UNUSABLE)
        if word >> 25 & 1:
            if function_code == RFE:
                self.status = self.status & ~0xF | self.status >> 2 & 0xF
            elif function_code == TLBR:
                self.entry_high, self.entry_low = self.tlb[self.index]
            elif function_code in (TLBWI, TLBWR):
                position = self.index if function_code == TLBWI else self.random_index
                self.tlb[position] = (self.entry_high, self.entry_low)
            else:
                position = self.probe()
                self.probe_failure = position is None
                if position is not None:
                    self.index = position
        elif rs == 0:
            self.set_delayed(rt, self.read_cop0(rd))
        else:
            self.write_cop0(rd, self.operand(rt))

    def cop2_instruction(self, word: int, branch_target: int) -> int | None:
        rs = (word >> 21) & 31
        rt = (word >> 16) & 31
        rd = (word >> 11) & 31
        command = bool(word >> 25 & 1)
        if not command and (rs not in (0, 2, 4, 6, 8) or (rs == 8 and rt > 1)):
            raise Trap(EXCEPTION_CODE_RESERVED_INSTRUCTION)
        if not self.cop2_usable:
            raise Trap(EXCEPTION_CODE_COPROCESSOR_UNUSABLE, coprocessor=2)
        if command:
            self.coprocessor2.command(word & COP2_COMMAND_MASK)
        elif rs == 8:
            self.previous_was_control_transfer = True
            return branch_target if rt == 0 else None
        elif rs in (0, 2):
            self.set_delayed(rt, self.coprocessor2.read((32 if rs == 2 else 0) + rd))
        else:
            self.coprocessor2.write((32 if rs == 6 else 0) + rd, self.operand(rt))
        return None

    def cop2_memory(self, opcode: int, address: int, rt: int) -> None:
        if not self.cop2_usable:
            raise Trap(EXCEPTION_CODE_COPROCESSOR_UNUSABLE, coprocessor=2)
        store = opcode == 0x3A
        self.check_data_address(address, 4, store=store)
        physical_address = self.translate(address, store=store)
        if not store:
            self.record_load(physical_address)
            self.coprocessor2.write(rt, self.load(physical_address, 4))
            return
        target = self.data_memory()
        if target is None:
            return
        data = self.coprocessor2.read(rt)
        target.record_request(physical_address, 0xF, data)
        if target.bus_error(physical_address):
            raise Trap(EXCEPTION_CODE_DATA_BUS_ERROR)
        if target is self.memory and physical_address == self.halt_address:
            self.halted = True
        target.write(physical_address, 4, data)

    def unaligned(self, opcode: int, address: int, rt_value: int) -> int:
        offset = address & 3
        base = address & ~3
        word = self.load(base, 4)
        bytes_from_most_significant = offset if self.memory.big_endian else 3 - offset
        if opcode == 0x22:
            keep = (1 << 8 * bytes_from_most_significant) - 1
            return (word << 8 * bytes_from_most_significant) & MASK | rt_value & keep
        keep = MASK ^ ((1 << 8 * (bytes_from_most_significant + 1)) - 1)
        return word >> 8 * (3 - bytes_from_most_significant) | rt_value & keep

    def unaligned_write(self, opcode: int, address: int, rt_value: int) -> tuple[int, int]:
        offset = address & 3
        bytes_from_most_significant = offset if self.memory.big_endian else 3 - offset
        if opcode == 0x2A:
            lanes = 0xF >> bytes_from_most_significant
            data = rt_value >> 8 * bytes_from_most_significant
        else:
            lanes = (0xF << (3 - bytes_from_most_significant)) & 0xF
            data = (rt_value << 8 * (3 - bytes_from_most_significant)) & MASK
        return lanes, data

    def execute(self, word: int) -> int | None:
        opcode = word >> 26
        self.executing_opcode = opcode
        rs = (word >> 21) & 31
        rt = (word >> 16) & 31
        rd = (word >> 11) & 31
        shift_amount = (word >> 6) & 31
        function_code = word & 63
        immediate = word & 0xFFFF
        signed_immediate = sign_extend(immediate, 16)
        rs_value, rt_value = self.operand(rs), self.operand(rt)
        branch_target = (self.next_pc + (signed_immediate << 2)) & MASK

        if opcode == 0:
            if function_code == 0x00:
                self.set(rd, rt_value << shift_amount)
            elif function_code == 0x02:
                self.set(rd, rt_value >> shift_amount)
            elif function_code == 0x03:
                self.set(rd, signed32(rt_value) >> shift_amount)
            elif function_code == 0x04:
                self.set(rd, rt_value << (rs_value & 31))
            elif function_code == 0x06:
                self.set(rd, rt_value >> (rs_value & 31))
            elif function_code == 0x07:
                self.set(rd, signed32(rt_value) >> (rs_value & 31))
            elif function_code == 0x08:
                self.previous_was_control_transfer = True
                return rs_value
            elif function_code == 0x09:
                self.set(rd, self.next_pc + 4)
                self.previous_was_control_transfer = True
                return rs_value
            elif function_code == 0x0C:
                raise Trap(EXCEPTION_CODE_SYSCALL)
            elif function_code == 0x0D:
                raise Trap(EXCEPTION_CODE_BREAKPOINT)
            elif function_code == 0x10:
                self.set(rd, self.hi)
            elif function_code == 0x11:
                self.hi = rs_value
            elif function_code == 0x12:
                self.set(rd, self.lo)
            elif function_code == 0x13:
                self.lo = rs_value
            elif function_code in MULTIPLY_DIVIDE_FUNCTION_CODES:
                mnemonic = MULTIPLY_DIVIDE_FUNCTION_CODES[function_code]
                self.hi, self.lo = multiply_divide(mnemonic, rs_value, rt_value)
            elif function_code in (0x20, 0x22):
                exact = signed32(rs_value) + signed32(rt_value) if function_code == 0x20 else signed32(rs_value) - signed32(rt_value)
                if not -(2**31) <= exact < 2**31:
                    raise Trap(EXCEPTION_CODE_OVERFLOW)
                self.set(rd, exact)
            elif function_code == 0x21:
                self.set(rd, rs_value + rt_value)
            elif function_code == 0x23:
                self.set(rd, rs_value - rt_value)
            elif function_code == 0x24:
                self.set(rd, rs_value & rt_value)
            elif function_code == 0x25:
                self.set(rd, rs_value | rt_value)
            elif function_code == 0x26:
                self.set(rd, rs_value ^ rt_value)
            elif function_code == 0x27:
                self.set(rd, ~(rs_value | rt_value))
            elif function_code == 0x2A:
                self.set(rd, int(signed32(rs_value) < signed32(rt_value)))
            elif function_code == 0x2B:
                self.set(rd, int(rs_value < rt_value))
            else:
                raise Trap(EXCEPTION_CODE_RESERVED_INSTRUCTION)
            return None

        if opcode == 1:
            self.previous_was_control_transfer = True
            if rt & 0x1E == 0x10:
                self.set(31, self.next_pc + 4)
            taken = (rs_value >> 31 == 1) if rt & 1 == 0 else (rs_value >> 31 == 0)
            return branch_target if taken else None

        if opcode in (0x02, 0x03):
            self.previous_was_control_transfer = True
            if opcode == 0x03:
                self.set(31, self.next_pc + 4)
            return (self.next_pc & 0xF000_0000) | (word & 0x03FF_FFFF) << 2

        if 0x04 <= opcode <= 0x07:
            self.previous_was_control_transfer = True
            taken = {
                0x04: rs_value == rt_value,
                0x05: rs_value != rt_value,
                0x06: signed32(rs_value) <= 0,
                0x07: signed32(rs_value) > 0,
            }[opcode]
            return branch_target if taken else None

        if opcode == 0x12 and self.profile is Profile.PLAYSTATION:
            return self.cop2_instruction(word, branch_target)

        if opcode == 0x08:
            exact = signed32(rs_value) + signed32(signed_immediate)
            if not -(2**31) <= exact < 2**31:
                raise Trap(EXCEPTION_CODE_OVERFLOW)
            self.set(rt, exact)
        elif opcode == 0x09:
            self.set(rt, rs_value + signed_immediate)
        elif opcode == 0x0A:
            self.set(rt, int(signed32(rs_value) < signed32(signed_immediate)))
        elif opcode == 0x0B:
            self.set(rt, int(rs_value < signed_immediate))
        elif opcode == 0x0C:
            self.set(rt, rs_value & immediate)
        elif opcode == 0x0D:
            self.set(rt, rs_value | immediate)
        elif opcode == 0x0E:
            self.set(rt, rs_value ^ immediate)
        elif opcode == 0x0F:
            self.set(rt, immediate << 16)
        elif opcode in (0x20, 0x21, 0x23, 0x24, 0x25, 0x22, 0x26):
            address = (rs_value + signed_immediate) & MASK
            size = {0x20: 1, 0x24: 1, 0x21: 2, 0x25: 2}.get(opcode, 4)
            self.check_data_address(address, 1 if opcode in (0x22, 0x26) else size, store=False)
            physical_address = self.translate(address, store=False)
            self.record_load(physical_address)
            if opcode in (0x22, 0x26):
                self.set_delayed(rt, self.unaligned(opcode, physical_address, self.registers[rt]))
            else:
                value = self.load(physical_address, size)
                self.set_delayed(rt, sign_extend(value, 8 * size) if opcode in (0x20, 0x21) else value)
        elif opcode in (0x28, 0x29, 0x2B, 0x2A, 0x2E):
            address = (rs_value + signed_immediate) & MASK
            size = {0x28: 1, 0x29: 2, 0x2B: 4}.get(opcode, 1)
            self.check_data_address(address, size, store=True)
            physical_address = self.translate(address, store=True)
            target = self.data_memory()
            if target is None:
                return None
            if opcode in (0x2A, 0x2E):
                lanes, data = self.unaligned_write(opcode, physical_address, rt_value)
            else:
                offset = physical_address & 3
                lane = 4 - size - offset if self.memory.big_endian else offset
                lanes = ((1 << size) - 1) << lane
                data = rt_value << (8 * lane)
            target.record_request(physical_address, lanes, data)
            if target.bus_error(physical_address):
                raise Trap(EXCEPTION_CODE_DATA_BUS_ERROR)
            if target is self.memory and physical_address == self.halt_address:
                self.halted = True
            if opcode in (0x2A, 0x2E):
                target.bus_write(physical_address, lanes, data)
            else:
                target.write(physical_address, size, rt_value)
        elif opcode in (0x32, 0x3A) and self.profile is Profile.PLAYSTATION:
            self.cop2_memory(opcode, (rs_value + signed_immediate) & MASK, rt)
        elif opcode == 0x10:
            self.cop0_instruction(word)
        elif opcode in (PLAYSTATION_COPROCESSOR_OPCODES if self.profile is Profile.PLAYSTATION else COPROCESSOR_OPCODES):
            raise Trap(EXCEPTION_CODE_COPROCESSOR_UNUSABLE, coprocessor=opcode & 3)
        else:
            raise Trap(EXCEPTION_CODE_RESERVED_INSTRUCTION)
        return None
