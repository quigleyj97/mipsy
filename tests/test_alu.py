"""pytest entry point: simulate the ALU with cocotb."""

from harness import run_cocotb


def test_alu() -> None:
    run_cocotb(toplevel="mips_alu", test_module="alu_tb", filesets=["rtl"])
