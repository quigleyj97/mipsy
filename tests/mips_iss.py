from __future__ import annotations

from dataclasses import dataclass, field

MASK = 0xFFFF_FFFF


class Unmodelled(Exception):
    pass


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
        return {rs_value: rt_value for rs_value, rt_value in self.bytes_.items() if rt_value}


@dataclass
class Machine:
    memory: Memory
    pc: int
    halt_address: int
    registers: list[int] = field(default_factory=lambda: [0] * 32)
    hi: int = 0
    lo: int = 0
    next_pc: int = 0
    halted: bool = False
    retired: int = 0

    def __post_init__(self) -> None:
        self.next_pc = self.pc + 4

    def set(self, register: int, value: int) -> None:
        if register:
            self.registers[register] = value & MASK

    def run(self, limit: int) -> None:
        while not self.halted:
            if self.retired >= limit:
                raise RuntimeError(f"no halt after {limit} instructions")
            self.step()

    def step(self) -> None:
        word = self.memory.read(self.pc, 4)
        target = self.next_pc + 4
        jump = self.execute(word)
        if jump is not None:
            target = jump
        self.pc, self.next_pc = self.next_pc, target
        self.retired += 1

    def unaligned(self, opcode: int, address: int, rt_value: int) -> int:
        offset = address & 3
        base = address & ~3
        word = self.memory.read(base, 4)
        from_msb = offset if self.memory.big_endian else 3 - offset
        if opcode == 0x22:
            keep = (1 << 8 * from_msb) - 1
            return (word << 8 * from_msb) & MASK | rt_value & keep
        keep = MASK ^ ((1 << 8 * (from_msb + 1)) - 1)
        return word >> 8 * (3 - from_msb) | rt_value & keep

    def store_unaligned(self, opcode: int, address: int, rt_value: int) -> None:
        offset = address & 3
        base = address & ~3
        from_msb = offset if self.memory.big_endian else 3 - offset
        if opcode == 0x2A:
            lanes = 0xF >> from_msb
            data = rt_value >> 8 * from_msb
        else:
            lanes = (0xF << (3 - from_msb)) & 0xF
            data = (rt_value << 8 * (3 - from_msb)) & MASK
        self.memory.bus_write(base, lanes, data)

    def execute(self, word: int) -> int | None:
        opcode = word >> 26
        rs = (word >> 21) & 31
        rt = (word >> 16) & 31
        rd = (word >> 11) & 31
        shift_amount = (word >> 6) & 31
        function_code = word & 63
        immediate = word & 0xFFFF
        signed_immediate = sign_extend(immediate, 16)
        rs_value, rt_value = self.registers[rs], self.registers[rt]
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
                return rs_value
            elif function_code == 0x09:
                self.set(rd, self.pc + 8)
                return rs_value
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
                    raise Unmodelled("overflow trap")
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
                raise Unmodelled(f"special function_code {function_code:#x}")
            return None

        if opcode == 1:
            if rt not in (0x00, 0x01, 0x10, 0x11):
                raise Unmodelled(f"regimm rt {rt:#x}")
            if rt & 0x10:
                self.set(31, self.pc + 8)
            taken = (rs_value >> 31 == 1) if rt & 1 == 0 else (rs_value >> 31 == 0)
            return branch_target if taken else None

        if opcode in (0x02, 0x03):
            if opcode == 0x03:
                self.set(31, self.pc + 8)
            return (self.next_pc & 0xF000_0000) | (word & 0x03FF_FFFF) << 2

        if 0x04 <= opcode <= 0x07:
            taken = {
                0x04: rs_value == rt_value,
                0x05: rs_value != rt_value,
                0x06: signed32(rs_value) <= 0,
                0x07: signed32(rs_value) > 0,
            }[opcode]
            return branch_target if taken else None

        if opcode == 0x08:
            exact = signed32(rs_value) + signed32(signed_immediate)
            if not -(2**31) <= exact < 2**31:
                raise Unmodelled("overflow trap")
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
            if opcode in (0x22, 0x26):
                self.set(rt, self.unaligned(opcode, address, rt_value))
            elif address % size:
                raise Unmodelled("address error")
            else:
                value = self.memory.read(address, size)
                self.set(rt, sign_extend(value, 8 * size) if opcode in (0x20, 0x21) else value)
        elif opcode in (0x28, 0x29, 0x2B, 0x2A, 0x2E):
            address = (rs_value + signed_immediate) & MASK
            if address == self.halt_address:
                self.halted = True
            if opcode in (0x2A, 0x2E):
                self.store_unaligned(opcode, address, rt_value)
            else:
                size = {0x28: 1, 0x29: 2, 0x2B: 4}[opcode]
                if address % size:
                    raise Unmodelled("address error")
                self.memory.write(address, size, rt_value)
        else:
            raise Unmodelled(f"opcode {opcode:#x}")
        return None
