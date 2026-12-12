from __future__ import annotations

from dataclasses import dataclass, field

MASK = 0xFFFF_FFFF


class Unmodelled(Exception):
    pass


def signed32(x: int) -> int:
    return x - (1 << 32) if x & 0x8000_0000 else x


def sext(value: int, bits: int) -> int:
    return (value - (1 << bits) if value >> (bits - 1) & 1 else value) & MASK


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
        return {a: b for a, b in self.bytes_.items() if b}


@dataclass
class Machine:
    memory: Memory
    pc: int
    halt_address: int
    regs: list[int] = field(default_factory=lambda: [0] * 32)
    npc: int = 0
    halted: bool = False
    retired: int = 0

    def __post_init__(self) -> None:
        self.npc = self.pc + 4

    def set(self, r: int, value: int) -> None:
        if r:
            self.regs[r] = value & MASK

    def run(self, limit: int) -> None:
        while not self.halted:
            if self.retired >= limit:
                raise RuntimeError(f"no halt after {limit} instructions")
            self.step()

    def step(self) -> None:
        word = self.memory.read(self.pc, 4)
        target = self.npc + 4
        jump = self.execute(word)
        if jump is not None:
            target = jump
        self.pc, self.npc = self.npc, target
        self.retired += 1

    def unaligned(self, op: int, address: int, rt_value: int) -> int:
        offset = address & 3
        base = address & ~3
        word = self.memory.read(base, 4)
        from_msb = offset if self.memory.big_endian else 3 - offset
        if op == 0x22:
            keep = (1 << 8 * from_msb) - 1
            return (word << 8 * from_msb) & MASK | rt_value & keep
        keep = MASK ^ ((1 << 8 * (from_msb + 1)) - 1)
        return word >> 8 * (3 - from_msb) | rt_value & keep

    def store_unaligned(self, op: int, address: int, rt_value: int) -> None:
        offset = address & 3
        base = address & ~3
        from_msb = offset if self.memory.big_endian else 3 - offset
        if op == 0x2A:
            lanes = 0xF >> from_msb
            data = rt_value >> 8 * from_msb
        else:
            lanes = (0xF << (3 - from_msb)) & 0xF
            data = (rt_value << 8 * (3 - from_msb)) & MASK
        self.memory.bus_write(base, lanes, data)

    def execute(self, word: int) -> int | None:
        op = word >> 26
        rs = (word >> 21) & 31
        rt = (word >> 16) & 31
        rd = (word >> 11) & 31
        shift_amount = (word >> 6) & 31
        funct = word & 63
        immediate = word & 0xFFFF
        signed_immediate = sext(immediate, 16)
        a, b = self.regs[rs], self.regs[rt]
        branch_target = (self.npc + (signed_immediate << 2)) & MASK

        if op == 0:
            if funct == 0x00:
                self.set(rd, b << shift_amount)
            elif funct == 0x02:
                self.set(rd, b >> shift_amount)
            elif funct == 0x03:
                self.set(rd, signed32(b) >> shift_amount)
            elif funct == 0x04:
                self.set(rd, b << (a & 31))
            elif funct == 0x06:
                self.set(rd, b >> (a & 31))
            elif funct == 0x07:
                self.set(rd, signed32(b) >> (a & 31))
            elif funct == 0x08:
                return a
            elif funct == 0x09:
                self.set(rd, self.pc + 8)
                return a
            elif funct in (0x20, 0x22):
                exact = signed32(a) + signed32(b) if funct == 0x20 else signed32(a) - signed32(b)
                if not -(2**31) <= exact < 2**31:
                    raise Unmodelled("overflow trap")
                self.set(rd, exact)
            elif funct == 0x21:
                self.set(rd, a + b)
            elif funct == 0x23:
                self.set(rd, a - b)
            elif funct == 0x24:
                self.set(rd, a & b)
            elif funct == 0x25:
                self.set(rd, a | b)
            elif funct == 0x26:
                self.set(rd, a ^ b)
            elif funct == 0x27:
                self.set(rd, ~(a | b))
            elif funct == 0x2A:
                self.set(rd, int(signed32(a) < signed32(b)))
            elif funct == 0x2B:
                self.set(rd, int(a < b))
            else:
                raise Unmodelled(f"special funct {funct:#x}")
            return None

        if op == 1:
            if rt not in (0x00, 0x01, 0x10, 0x11):
                raise Unmodelled(f"regimm rt {rt:#x}")
            if rt & 0x10:
                self.set(31, self.pc + 8)
            taken = (a >> 31 == 1) if rt & 1 == 0 else (a >> 31 == 0)
            return branch_target if taken else None

        if op in (0x02, 0x03):
            if op == 0x03:
                self.set(31, self.pc + 8)
            return (self.npc & 0xF000_0000) | (word & 0x03FF_FFFF) << 2

        if 0x04 <= op <= 0x07:
            taken = {
                0x04: a == b,
                0x05: a != b,
                0x06: signed32(a) <= 0,
                0x07: signed32(a) > 0,
            }[op]
            return branch_target if taken else None

        if op == 0x08:
            exact = signed32(a) + signed32(signed_immediate)
            if not -(2**31) <= exact < 2**31:
                raise Unmodelled("overflow trap")
            self.set(rt, exact)
        elif op == 0x09:
            self.set(rt, a + signed_immediate)
        elif op == 0x0A:
            self.set(rt, int(signed32(a) < signed32(signed_immediate)))
        elif op == 0x0B:
            self.set(rt, int(a < signed_immediate))
        elif op == 0x0C:
            self.set(rt, a & immediate)
        elif op == 0x0D:
            self.set(rt, a | immediate)
        elif op == 0x0E:
            self.set(rt, a ^ immediate)
        elif op == 0x0F:
            self.set(rt, immediate << 16)
        elif op in (0x20, 0x21, 0x23, 0x24, 0x25, 0x22, 0x26):
            address = (a + signed_immediate) & MASK
            size = {0x20: 1, 0x24: 1, 0x21: 2, 0x25: 2}.get(op, 4)
            if op in (0x22, 0x26):
                self.set(rt, self.unaligned(op, address, b))
            elif address % size:
                raise Unmodelled("address error")
            else:
                value = self.memory.read(address, size)
                self.set(rt, sext(value, 8 * size) if op in (0x20, 0x21) else value)
        elif op in (0x28, 0x29, 0x2B, 0x2A, 0x2E):
            address = (a + signed_immediate) & MASK
            if address == self.halt_address:
                self.halted = True
            if op in (0x2A, 0x2E):
                self.store_unaligned(op, address, b)
            else:
                size = {0x28: 1, 0x29: 2, 0x2B: 4}[op]
                if address % size:
                    raise Unmodelled("address error")
                self.memory.write(address, size, b)
        else:
            raise Unmodelled(f"opcode {op:#x}")
        return None
