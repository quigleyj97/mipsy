from __future__ import annotations

import os
import random
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.triggers import Timer
from pkg_consts import read_constants

if TYPE_CHECKING:
    from stubs.mips_load_store import MipsLoadStore as DUT
else:
    DUT = Any

MEM = read_constants("MEM", "mem_op_t")
LOADS = ("LB", "LBU", "LH", "LHU", "LW", "LWL", "LWR")
STORES = ("SB", "SH", "SW", "SWL", "SWR")
BIG_ENDIAN = os.environ["MIPSY_BIG_ENDIAN"] == "1"


def lane_of(offset: int) -> int:
    return 3 - offset if BIG_ENDIAN else offset


def bus_word(memory: list[int]) -> int:
    return sum(memory[offset] << 8 * lane_of(offset) for offset in range(4))


def reg_bytes(value: int) -> list[int]:
    return [(value >> 8 * i) & 0xFF for i in range(4)]


def from_reg_bytes(b: list[int]) -> int:
    return sum(byte << 8 * i for i, byte in enumerate(b))


def sext(value: int, bits: int) -> int:
    return (value - (1 << bits) if value >> (bits - 1) & 1 else value) & 0xFFFF_FFFF


def misaligned(op: str, offset: int) -> bool:
    if op in ("LH", "LHU", "SH"):
        return offset & 1 == 1
    if op in ("LW", "SW"):
        return offset != 0
    return False


def ordered(memory: list[int], first: int, count: int) -> int:
    chunk = memory[first:first + count]
    if not BIG_ENDIAN:
        chunk = chunk[::-1]
    return int.from_bytes(bytes(chunk), "big")


def load_model(op: str, offset: int, memory: list[int], rt: int) -> int:
    if op == "LB":
        return sext(memory[offset], 8)
    if op == "LBU":
        return memory[offset]
    if op == "LH":
        return sext(ordered(memory, offset, 2), 16)
    if op == "LHU":
        return ordered(memory, offset, 2)
    if op == "LW":
        return ordered(memory, 0, 4)
    reg = reg_bytes(rt)
    if op == "LWL" and BIG_ENDIAN:
        for i in range(4 - offset):
            reg[3 - i] = memory[offset + i]
    elif op == "LWR" and BIG_ENDIAN:
        for j in range(offset + 1):
            reg[j] = memory[offset - j]
    elif op == "LWL":
        for j in range(offset + 1):
            reg[3 - j] = memory[offset - j]
    else:
        for i in range(4 - offset):
            reg[i] = memory[offset + i]
    return from_reg_bytes(reg)


def store_model(op: str, offset: int, memory: list[int], rt: int) -> list[int]:
    result = list(memory)
    reg = reg_bytes(rt)
    if op == "SB":
        result[offset] = reg[0]
    elif op in ("SH", "SW"):
        size = 2 if op == "SH" else 4
        start = offset if op == "SH" else 0
        for i in range(size):
            significance = size - 1 - i if BIG_ENDIAN else i
            result[start + i] = reg[significance]
    elif (op == "SWL") == BIG_ENDIAN:
        for i in range(4 - offset):
            result[offset + i] = reg[3 - i] if op == "SWL" else reg[i]
    else:
        for j in range(offset + 1):
            result[offset - j] = reg[j] if op == "SWR" else reg[3 - j]
    return result


def apply_bus_write(memory: list[int], enables: int, data: int) -> list[int]:
    result = list(memory)
    for offset in range(4):
        lane = lane_of(offset)
        if enables >> lane & 1:
            result[offset] = data >> 8 * lane & 0xFF
    return result


async def check(dut: DUT, op: str, offset: int, memory: list[int], rt: int) -> None:
    dut.memory_operation.value = MEM[op]
    dut.byte_offset.value = offset
    dut.register_value.value = rt
    dut.bus_read_data.value = bus_word(memory)
    await Timer(1, unit="ns")

    where = f"{op} offset={offset} memory={bytes(memory).hex()} rt={rt:#010x}"
    assert int(dut.address_error.value) == int(misaligned(op, offset)), f"{where}: address_error"
    if misaligned(op, offset):
        return
    enables = dut.bus_byte_enable.value.to_unsigned()
    if op in LOADS:
        assert enables == 0, f"{where}: load drives byte enables {enables:04b}"
        got = dut.load_result.value.to_unsigned()
        expected = load_model(op, offset, memory, rt)
        assert got == expected, f"{where}: loaded {got:#010x}, expected {expected:#010x}"
    else:
        written = apply_bus_write(memory, enables, dut.bus_write_data.value.to_unsigned())
        expected_memory = store_model(op, offset, memory, rt)
        assert written == expected_memory, (
            f"{where}: memory became {bytes(written).hex()}, expected {bytes(expected_memory).hex()}"
        )


@cocotb.test()
async def model_sanity(dut: DUT) -> None:
    memory = [0x11, 0x22, 0x33, 0x44]
    rt = 0xAABB_CCDD
    if BIG_ENDIAN:
        assert load_model("LW", 0, memory, rt) == 0x1122_3344
        assert load_model("LWL", 1, memory, rt) == 0x2233_44DD
        assert load_model("LWR", 1, memory, rt) == 0xAABB_1122
        assert store_model("SWL", 1, memory, rt) == [0x11, 0xAA, 0xBB, 0xCC]
        assert store_model("SWR", 1, memory, rt) == [0xCC, 0xDD, 0x33, 0x44]
    else:
        assert load_model("LW", 0, memory, rt) == 0x4433_2211
        assert load_model("LWL", 1, memory, rt) == 0x2211_CCDD
        assert load_model("LWR", 1, memory, rt) == 0xAA44_3322
        assert store_model("SWL", 1, memory, rt) == [0xBB, 0xAA, 0x33, 0x44]
        assert store_model("SWR", 1, memory, rt) == [0x11, 0xDD, 0xCC, 0xBB]
    for op in LOADS + STORES:
        for offset in range(4):
            await check(dut, op, offset, memory, rt)


@cocotb.test()
async def unaligned_pairs_load_a_whole_word(dut: DUT) -> None:
    rng = random.Random(0x2005)
    stream = [rng.getrandbits(8) for _ in range(8)]
    for start in range(1, 4):
        expected = ordered(stream, start, 4)
        left, right = (start, start + 3) if BIG_ENDIAN else (start + 3, start)
        value = 0xDEAD_BEEF
        for op, address in (("LWL", left), ("LWR", right)):
            word = stream[address & ~3:(address & ~3) + 4]
            await check(dut, op, address & 3, word, value)
            value = load_model(op, address & 3, word, value)
        assert value == expected, f"start={start}: {value:#010x} != {expected:#010x}"


@cocotb.test()
async def random_against_model(dut: DUT) -> None:
    rng = random.Random(0x2006)
    for _ in range(3000):
        await check(
            dut,
            rng.choice(LOADS + STORES),
            rng.getrandbits(2),
            [rng.getrandbits(8) for _ in range(4)],
            rng.getrandbits(32),
        )
