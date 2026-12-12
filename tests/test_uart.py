from harness import ROOT, run_cocotb


def test_uart() -> None:
    run_cocotb(
        toplevel="mips_uart",
        test_module="uart_tb",
        filesets=[ROOT / "rtl" / "uart.vhdl"],
        parameters={"CLOCK_FREQUENCY": 80, "BAUD_RATE": 10},
    )
