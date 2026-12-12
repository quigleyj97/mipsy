import pytest
from harness import ROOT, run_cocotb
from mips_asm import assemble, firmware_package

RESET_VECTOR = 0xBFC0_0000

FIRMWARE = """
    lui $s0, 0xbf00
    li $t0, 0xa5
    sw $t0, 0($s0)
    lui $s1, 0x8000
    li $t1, 0x12345678
    sw $t1, 0x1000($s1)
    lw $t2, 0x1000($s1)
    srl $t3, $t2, 24
    lw $t4, 0($s0)
    addu $t5, $t3, $t4
    sw $t5, 0($s0)
    lb $t6, 0x1003($s1)
    sw $t6, 0($s0)
echo:
    lw $t7, 4($s0)
    sw $t7, 0($s0)
    b echo
    nop
"""


@pytest.mark.parametrize("big_endian", [True, False], ids=["big_endian", "little_endian"])
def test_soc(big_endian: bool) -> None:
    package = ROOT / "build" / "sim" / "mips_soc_firmware" / "mipsy_firmware_pkg.vhd"
    package.parent.mkdir(parents=True, exist_ok=True)
    package.write_text(firmware_package(assemble(FIRMWARE, RESET_VECTOR)))
    run_cocotb(
        toplevel="mips_soc",
        test_module="soc_tb",
        filesets=["rtl", package, "soc"],
        parameters={"BIG_ENDIAN": big_endian},
        extra_env={"MIPSY_BIG_ENDIAN": str(int(big_endian))},
    )
