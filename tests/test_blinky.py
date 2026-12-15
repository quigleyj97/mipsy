"""pytest entry point: simulate blinky with cocotb."""

from harness import run_cocotb

COUNTER_BITS = 10  # small counter so the LEDs move every 4 cycles in simulation


def test_blinky() -> None:
    run_cocotb(
        toplevel="blinky",
        test_module="blinky_tb",
        filesets=["blinky"],
        parameters={"COUNTER_BITS": COUNTER_BITS},
        extra_env={"BLINKY_COUNTER_BITS": str(COUNTER_BITS)},
    )
