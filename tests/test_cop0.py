from harness import run_cocotb


def test_cop0() -> None:
    run_cocotb(toplevel="mips_cop0", test_module="cop0_tb", filesets=["rtl"])


def test_cop0_playstation() -> None:
    run_cocotb(
        toplevel="mips_cop0",
        test_module="cop0_tb",
        filesets=["rtl"],
        parameters={"PROFILE": "PROFILE_PLAYSTATION"},
        extra_env={"MIPSY_PROFILE": "playstation"},
    )
