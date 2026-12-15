import pytest
from harness import run_cocotb


@pytest.mark.parametrize("big_endian", [True, False], ids=["big_endian", "little_endian"])
def test_core(big_endian: bool) -> None:
    run_cocotb(
        toplevel="mips_core",
        test_module="core_tb",
        filesets=["rtl"],
        parameters={"BIG_ENDIAN": big_endian},
        extra_env={"MIPSY_BIG_ENDIAN": str(int(big_endian))},
    )


@pytest.mark.parametrize("big_endian", [True, False], ids=["big_endian", "little_endian"])
def test_core_with_wait_states(big_endian: bool) -> None:
    run_cocotb(
        toplevel="mips_core",
        test_module="core_tb",
        filesets=["rtl"],
        parameters={"BIG_ENDIAN": big_endian},
        extra_env={"MIPSY_BIG_ENDIAN": str(int(big_endian)), "MIPSY_WAIT_STATES": "1"},
    )
