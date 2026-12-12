import pytest
from harness import run_cocotb


@pytest.mark.parametrize("big_endian", [True, False], ids=["big_endian", "little_endian"])
def test_load_store(big_endian: bool) -> None:
    run_cocotb(
        toplevel="mips_load_store",
        test_module="load_store_tb",
        filesets=["rtl"],
        parameters={"BIG_ENDIAN": big_endian},
        extra_env={"MIPSY_BIG_ENDIAN": str(int(big_endian))},
    )
