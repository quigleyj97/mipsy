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

MEMORY = read_constants("MEMORY", "memory_operation_t")
LOAD_MNEMONICS = ("LB", "LBU", "LH", "LHU", "LW", "LWL", "LWR")
STORE_MNEMONICS = ("SB", "SH", "SW", "SWL", "SWR")
BIG_ENDIAN = os.environ["MIPSY_BIG_ENDIAN"] == "1"


def lane_of(offset: int) -> int:
    return 3 - offset if BIG_ENDIAN else offset


def bus_word(memory: list[int]) -> int:
    return sum(memory[offset] << 8 * lane_of(offset) for offset in range(4))


def split_into_bytes(value: int) -> list[int]:
    return [(value >> 8 * i) & 0xFF for i in range(4)]


def word_from_bytes(bytes_by_significance: list[int]) -> int:
    return sum(byte << 8 * i for i, byte in enumerate(bytes_by_significance))


def sign_extend(value: int, bits: int) -> int:
    return (value - (1 << bits) if value >> (bits - 1) & 1 else value) & 0xFFFF_FFFF


def misaligned(operation: str, offset: int) -> bool:
    if operation in ("LH", "LHU", "SH"):
        return offset & 1 == 1
    if operation in ("LW", "SW"):
        return offset != 0
    return False


def ordered(memory: list[int], first: int, count: int) -> int:
    chunk = memory[first:first + count]
    if not BIG_ENDIAN:
        chunk = chunk[::-1]
    return int.from_bytes(bytes(chunk), "big")


def load_model(operation: str, offset: int, memory: list[int], register_value: int) -> int:
    if operation == "LB":
        return sign_extend(memory[offset], 8)
    if operation == "LBU":
        return memory[offset]
    if operation == "LH":
        return sign_extend(ordered(memory, offset, 2), 16)
    if operation == "LHU":
        return ordered(memory, offset, 2)
    if operation == "LW":
        return ordered(memory, 0, 4)
    register_bytes = split_into_bytes(register_value)
    if operation == "LWL" and BIG_ENDIAN:
        for i in range(4 - offset):
            register_bytes[3 - i] = memory[offset + i]
    elif operation == "LWR" and BIG_ENDIAN:
        for j in range(offset + 1):
            register_bytes[j] = memory[offset - j]
    elif operation == "LWL":
        for j in range(offset + 1):
            register_bytes[3 - j] = memory[offset - j]
    else:
        for i in range(4 - offset):
            register_bytes[i] = memory[offset + i]
    return word_from_bytes(register_bytes)


def store_model(operation: str, offset: int, memory: list[int], register_value: int) -> list[int]:
    result = list(memory)
    register_bytes = split_into_bytes(register_value)
    if operation == "SB":
        result[offset] = register_bytes[0]
    elif operation in ("SH", "SW"):
        size = 2 if operation == "SH" else 4
        start = offset if operation == "SH" else 0
        for i in range(size):
            significance = size - 1 - i if BIG_ENDIAN else i
            result[start + i] = register_bytes[significance]
    elif (operation == "SWL") == BIG_ENDIAN:
        for i in range(4 - offset):
            result[offset + i] = register_bytes[3 - i] if operation == "SWL" else register_bytes[i]
    else:
        for j in range(offset + 1):
            result[offset - j] = register_bytes[j] if operation == "SWR" else register_bytes[3 - j]
    return result


def apply_bus_write(memory: list[int], enables: int, data: int) -> list[int]:
    result = list(memory)
    for offset in range(4):
        lane = lane_of(offset)
        if enables >> lane & 1:
            result[offset] = data >> 8 * lane & 0xFF
    return result


async def check(dut: DUT, operation: str, offset: int, memory: list[int], register_value: int) -> None:
    dut.memory_operation.value = MEMORY[operation]
    dut.byte_offset.value = offset
    dut.register_value.value = register_value
    dut.bus_read_data.value = bus_word(memory)
    await Timer(1, unit="ns")

    where = f"{operation} offset={offset} memory={bytes(memory).hex()} register_value={register_value:#010x}"
    assert int(dut.address_error.value) == int(misaligned(operation, offset)), f"{where}: address_error"
    if misaligned(operation, offset):
        return
    enables = dut.bus_byte_enable.value.to_unsigned()
    if operation in LOAD_MNEMONICS:
        assert enables == 0, f"{where}: load drives byte enables {enables:04b}"
        got = dut.load_result.value.to_unsigned()
        expected = load_model(operation, offset, memory, register_value)
        assert got == expected, f"{where}: loaded {got:#010x}, expected {expected:#010x}"
    else:
        written = apply_bus_write(memory, enables, dut.bus_write_data.value.to_unsigned())
        expected_memory = store_model(operation, offset, memory, register_value)
        assert written == expected_memory, (
            f"{where}: memory became {bytes(written).hex()}, expected {bytes(expected_memory).hex()}"
        )


@cocotb.test()
async def model_sanity(dut: DUT) -> None:
    memory = [0x11, 0x22, 0x33, 0x44]
    register_value = 0xAABB_CCDD
    if BIG_ENDIAN:
        assert load_model("LW", 0, memory, register_value) == 0x1122_3344
        assert load_model("LWL", 1, memory, register_value) == 0x2233_44DD
        assert load_model("LWR", 1, memory, register_value) == 0xAABB_1122
        assert store_model("SWL", 1, memory, register_value) == [0x11, 0xAA, 0xBB, 0xCC]
        assert store_model("SWR", 1, memory, register_value) == [0xCC, 0xDD, 0x33, 0x44]
    else:
        assert load_model("LW", 0, memory, register_value) == 0x4433_2211
        assert load_model("LWL", 1, memory, register_value) == 0x2211_CCDD
        assert load_model("LWR", 1, memory, register_value) == 0xAA44_3322
        assert store_model("SWL", 1, memory, register_value) == [0xBB, 0xAA, 0x33, 0x44]
        assert store_model("SWR", 1, memory, register_value) == [0x11, 0xDD, 0xCC, 0xBB]
    for operation in LOAD_MNEMONICS + STORE_MNEMONICS:
        for offset in range(4):
            await check(dut, operation, offset, memory, register_value)


@cocotb.test()
async def unaligned_pairs_load_a_whole_word(dut: DUT) -> None:
    randomizer = random.Random(0x2005)
    stream = [randomizer.getrandbits(8) for _ in range(8)]
    for start in range(1, 4):
        expected = ordered(stream, start, 4)
        left, right = (start, start + 3) if BIG_ENDIAN else (start + 3, start)
        value = 0xDEAD_BEEF
        for operation, address in (("LWL", left), ("LWR", right)):
            word = stream[address & ~3:(address & ~3) + 4]
            await check(dut, operation, address & 3, word, value)
            value = load_model(operation, address & 3, word, value)
        assert value == expected, f"start={start}: {value:#010x} != {expected:#010x}"


@cocotb.test()
async def random_against_model(dut: DUT) -> None:
    randomizer = random.Random(0x2006)
    for _ in range(3000):
        await check(
            dut,
            randomizer.choice(LOAD_MNEMONICS + STORE_MNEMONICS),
            randomizer.getrandbits(2),
            [randomizer.getrandbits(8) for _ in range(4)],
            randomizer.getrandbits(32),
        )
