from harness import run_cocotb


def test_regfile() -> None:
    run_cocotb(toplevel="mips_regfile", test_module="regfile_tb", filesets=["rtl"])
