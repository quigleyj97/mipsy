from harness import run_cocotb


def test_tlb() -> None:
    run_cocotb(toplevel="mips_tlb", test_module="tlb_tb", filesets=["rtl"])
