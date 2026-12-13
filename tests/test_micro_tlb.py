from harness import run_cocotb


def test_micro_tlb() -> None:
    run_cocotb(toplevel="mips_micro_tlb", test_module="micro_tlb_tb", filesets=["rtl"])
