from harness import run_cocotb


def test_muldiv() -> None:
    run_cocotb(toplevel="mips_muldiv", test_module="muldiv_tb", filesets=["rtl"])
