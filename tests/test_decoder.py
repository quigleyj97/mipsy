from harness import run_cocotb


def test_decoder() -> None:
    run_cocotb(toplevel="mips_decoder", test_module="decoder_tb", filesets=["rtl"])


def test_decoder_playstation() -> None:
    run_cocotb(
        toplevel="mips_decoder",
        test_module="decoder_tb",
        filesets=["rtl"],
        parameters={"PROFILE": "PROFILE_PLAYSTATION"},
        extra_env={"MIPSY_PROFILE": "playstation"},
    )
