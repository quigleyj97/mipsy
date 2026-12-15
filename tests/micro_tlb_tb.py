from __future__ import annotations

import random
from typing import TYPE_CHECKING, Any

import cocotb
from cocotb.triggers import Timer

if TYPE_CHECKING:
    from stubs.mips_micro_tlb import MipsMicroTlb as DUT
else:
    DUT = Any

ENTRY_COUNT = 2


class Model:
    def __init__(self) -> None:
        self.translations: dict[int, tuple[int, bool]] = {}

    def use(self, page: int) -> None:
        if page in self.translations:
            self.translations[page] = self.translations.pop(page)

    def fill(self, page: int, frame: int, noncacheable: bool) -> None:
        if len(self.translations) == ENTRY_COUNT:
            del self.translations[next(iter(self.translations))]
        self.translations[page] = (frame, noncacheable)


async def start(dut: DUT) -> Model:
    dut.clk.value = 0
    dut.tlb_shutdown.value = 0
    dut.fill_enable.value = 0
    dut.fill_page.value = 0
    dut.fill_frame.value = 0
    dut.fill_noncacheable.value = 0
    dut.lookup_page.value = 0
    dut.flush.value = 1
    await tick(dut)
    dut.flush.value = 0
    return Model()


async def tick(dut: DUT) -> None:
    await Timer(1, unit="ns")
    dut.clk.value = 1
    await Timer(1, unit="ns")
    dut.clk.value = 0


async def lookup(dut: DUT, model: Model, page: int, shutdown: bool = False) -> None:
    dut.lookup_page.value = page
    dut.tlb_shutdown.value = int(shutdown)
    await Timer(1, unit="ns")
    expected_hit = page in model.translations and not shutdown
    where = f"page {page:#x}, shutdown {shutdown}, remembered {model.translations}"
    assert int(dut.lookup_hit.value) == expected_hit, where
    if expected_hit:
        frame, noncacheable = model.translations[page]
        assert dut.lookup_frame.value.to_unsigned() == frame, where
        assert int(dut.lookup_noncacheable.value) == noncacheable, where


async def fill(
    dut: DUT, model: Model, page: int, frame: int, flush: bool = False, noncacheable: bool = False
) -> None:
    dut.lookup_page.value = page
    dut.fill_page.value = page
    dut.fill_frame.value = frame
    dut.fill_noncacheable.value = int(noncacheable)
    dut.fill_enable.value = 1
    dut.flush.value = int(flush)
    await tick(dut)
    dut.fill_enable.value = 0
    dut.flush.value = 0
    if flush:
        model.translations.clear()
    else:
        model.fill(page, frame, noncacheable)


@cocotb.test()
async def replaces_least_recently_used(dut: DUT) -> None:
    model = await start(dut)
    await lookup(dut, model, 0)
    await fill(dut, model, 0x00010, 0xABCDE)
    await fill(dut, model, 0xC0020, 0x12345)
    for recently_used, replacement in ((0x00010, 0x00030), (0x00030, 0x00040), (0x00030, 0x00050)):
        await lookup(dut, model, recently_used)
        await tick(dut)
        model.use(recently_used)
        await fill(dut, model, replacement, replacement ^ 0xFFFFF)
        assert recently_used in model.translations
        for page in (0x00010, 0xC0020, 0x00030, 0x00040, 0x00050):
            await lookup(dut, model, page)


@cocotb.test()
async def every_page_bit_is_compared(dut: DUT) -> None:
    model = await start(dut)
    for page in (0x5A5A5, 0xA5A5A):
        await fill(dut, model, page, page ^ 0x0FF0F)
        for bit in range(20):
            await lookup(dut, model, page ^ 1 << bit)
        await lookup(dut, model, page)


@cocotb.test()
async def flush_and_shutdown(dut: DUT) -> None:
    model = await start(dut)
    await fill(dut, model, 1, 0x11111)
    await fill(dut, model, 2, 0x22222)
    for page in (1, 2):
        await lookup(dut, model, page, shutdown=True)
        await lookup(dut, model, page)
    await fill(dut, model, 3, 0x33333, flush=True)
    for page in (1, 2, 3):
        await lookup(dut, model, page)


@cocotb.test()
async def random_operations(dut: DUT) -> None:
    model = await start(dut)
    randomizer = random.Random(0x2010)
    for _ in range(4000):
        page = randomizer.randrange(5)
        await lookup(dut, model, page, shutdown=randomizer.randrange(20) == 0)
        if page in model.translations:
            await tick(dut)
            model.use(page)
        else:
            await fill(
                dut,
                model,
                page,
                randomizer.getrandbits(20),
                flush=randomizer.randrange(20) == 0,
                noncacheable=bool(randomizer.getrandbits(1)),
            )
