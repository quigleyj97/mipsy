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


@pytest.mark.parametrize("wait_states", [False, True], ids=["no_wait_states", "wait_states"])
def test_core_playstation(wait_states: bool) -> None:
    run_cocotb(
        toplevel="mips_core",
        test_module="core_tb",
        filesets=["rtl"],
        parameters={"BIG_ENDIAN": False, "PROFILE": "PROFILE_PLAYSTATION"},
        extra_env={"MIPSY_BIG_ENDIAN": "0", "MIPSY_WAIT_STATES": str(int(wait_states)), "MIPSY_PROFILE": "playstation"},
    )
