    lui $s0, 0xbf00
loop:
    lui $t1, 0x0010
delay:
    addiu $t1, $t1, -1
    bgtz $t1, delay
    nop
    addiu $s1, $s1, 1
    lw $t2, 4($s0)
    srl $t2, $t2, 1
    xor $t3, $s1, $t2
    sw $t3, 0($s0)
    b loop
    nop
