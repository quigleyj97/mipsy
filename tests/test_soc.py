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
    lw $t8, 12($s0)
    andi $t8, $t8, 2
    beq $t8, $0, echo
    nop
    lw $t9, 8($s0)
wait_for_transmitter:
    lw $t8, 12($s0)
    andi $t8, $t8, 1
    beq $t8, $0, wait_for_transmitter
    nop
    sw $t9, 8($s0)
    b echo
    nop
"""


UART_REGISTERS_FIRMWARE = """
    lui $s0, 0xbf00
wait_for_byte:
    lw $t0, 12($s0)
    andi $t0, $t0, 2
    beq $t0, $0, wait_for_byte
    nop
    li $t1, 0x00410000
    mtc0 $t1, $12
    lw $t2, 8($s0)
    li $t1, 0x00400000
    mtc0 $t1, $12
    li $a0, 0x2a
    jal putc
    nop
    lw $a0, 12($s0)
    jal putc
    nop
    lw $a0, 8($s0)
    jal putc
    nop
    lw $a0, 12($s0)
    jal putc
    nop
done:
    b done
    nop
putc:
    lw $t0, 12($s0)
    andi $t0, $t0, 1
    beq $t0, $0, putc
    nop
    jr $ra
    sw $a0, 8($s0)
"""


BUS_ERROR_FIRMWARE = """
    j boot
    nop
    .org 0xbfc00180
    mfc0 $k0, $13
    jal putc
    andi $a0, $k0, 0x7c
    mfc0 $k0, $14
    addiu $k0, $k0, 4
    beq $s7, $0, resume
    nop
    move $k0, $s7
resume:
    jr $k0
    rfe
boot:
    lui $s0, 0xbf00
    lui $s1, 0x8000
    lui $s2, 0xbfc0
    move $s7, $0
    li $t0, 0x5a
    sw $t0, 0x3ffc($s1)
    lw $a0, 0x3ffc($s2)
    jal putc
    nop
    sw $0, 0x4000($s1)
    sw $0, 0x7ffc($s1)
    lw $t1, 0x4000($s2)
    lw $t1, -4($s2)
    lw $t1, 0x10($s0)
    sw $0, -4($s0)
    lw $a0, 0x3ffc($s1)
    jal putc
    nop
    lw $t1, 0($s1)
    lw $t2, 0($s2)
    xor $a0, $t1, $t2
    jal putc
    nop
    li $t0, 0x00002000
    mtc0 $t0, $10
    li $t0, 0x20000700
    mtc0 $t0, $2
    mtc0 $0, $0
    tlbwi
    lw $t1, 0x2000($0)
    li $t0, 0x00000700
    mtc0 $t0, $2
    tlbwi
    lw $a0, 0x2ffc($0)
    jal putc
    nop
    la $s7, after_fetch_from_devices
    jr $s0
    nop
after_fetch_from_devices:
    la $s7, after_fetch_past_memory
    li $t0, 0x80003ffc
    sw $0, 0($t0)
    jr $t0
    nop
after_fetch_past_memory:
    li $a0, 0x21
    jal putc
    nop
done:
    b done
    nop
putc:
    lui $k1, 0xbf00
wait_for_transmitter:
    lw $t9, 12($k1)
    andi $t9, $t9, 1
    beq $t9, $0, wait_for_transmitter
    nop
    jr $ra
    sw $a0, 8($k1)
"""


def run_soc(firmware: str, test_module: str, big_endian: bool) -> None:
    package = ROOT / "build" / "sim" / "mips_soc_firmware" / "mipsy_firmware_pkg.vhd"
    package.parent.mkdir(parents=True, exist_ok=True)
    package.write_text(firmware_package(assemble(firmware, RESET_VECTOR)))
    run_cocotb(
        toplevel="mips_soc",
        test_module=test_module,
        filesets=["rtl", package, "soc"],
        parameters={"BIG_ENDIAN": big_endian, "CLOCK_FREQUENCY": 80, "BAUD_RATE": 10},
        extra_env={"MIPSY_BIG_ENDIAN": str(int(big_endian))},
    )


@pytest.mark.parametrize("big_endian", [True, False], ids=["big_endian", "little_endian"])
def test_soc(big_endian: bool) -> None:
    run_soc(FIRMWARE, "soc_tb", big_endian)


@pytest.mark.parametrize("big_endian", [True, False], ids=["big_endian", "little_endian"])
def test_board_firmware(big_endian: bool) -> None:
    run_soc((ROOT / "firmware" / "blink.s").read_text(), "board_firmware_tb", big_endian)


@pytest.mark.parametrize("big_endian", [True, False], ids=["big_endian", "little_endian"])
def test_uart_registers(big_endian: bool) -> None:
    run_soc(UART_REGISTERS_FIRMWARE, "uart_registers_tb", big_endian)


@pytest.mark.parametrize("big_endian", [True, False], ids=["big_endian", "little_endian"])
def test_bus_errors(big_endian: bool) -> None:
    run_soc(BUS_ERROR_FIRMWARE, "bus_errors_tb", big_endian)
