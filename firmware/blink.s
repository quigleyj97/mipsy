    lui $s0, 0xbf00
    la $s2, greeting
print:
    lw $a0, 0($s2)
    beq $a0, $0, loop
    nop
    jal putc
    addiu $s2, $s2, 4
    b print
    nop
loop:
    lui $t1, 0x0010
delay:
    lw $t4, 12($s0)
    andi $t4, $t4, 2
    beq $t4, $0, no_byte
    nop
    lw $a0, 8($s0)
    jal putc
    nop
no_byte:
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
putc:
    lw $t4, 12($s0)
    andi $t4, $t4, 1
    beq $t4, $0, putc
    nop
    jr $ra
    sw $a0, 8($s0)
greeting:
    .word 0x6d
    .word 0x69
    .word 0x70
    .word 0x73
    .word 0x79
    .word 0x0d
    .word 0x0a
    .word 0
