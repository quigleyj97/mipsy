-- Types and constants shared across the mipsy datapath.
library ieee;
use ieee.std_logic_1164.all;

package mipsy_pkg is

  -- ALU operation select, driven by the decoder.
  --
  -- tests/alu_tb.py reads the ALU_* constants out of this file, so keep each on
  -- one line in exactly this form (spacing and trailing comment are free):
  --   constant ALU_<NAME> : alu_op_t := "<binary>";
  subtype alu_op_t is std_ulogic_vector(3 downto 0);

  constant ALU_ADD  : alu_op_t := "0000";  -- a + b       (ADD, ADDU, ADDI, ADDIU, load/store addresses)
  constant ALU_SUB  : alu_op_t := "0001";  -- a - b       (SUB, SUBU)
  constant ALU_AND  : alu_op_t := "0010";  -- a and b     (AND, ANDI)
  constant ALU_OR   : alu_op_t := "0011";  -- a or b      (OR, ORI)
  constant ALU_XOR  : alu_op_t := "0100";  -- a xor b     (XOR, XORI)
  constant ALU_NOR  : alu_op_t := "0101";  -- a nor b     (NOR)
  constant ALU_SLT  : alu_op_t := "0110";  -- signed a < b   -> 1 or 0 (SLT, SLTI)
  constant ALU_SLTU : alu_op_t := "0111";  -- unsigned a < b -> 1 or 0 (SLTU, SLTIU)
  constant ALU_SLL  : alu_op_t := "1000";  -- b << shamt              (SLL, SLLV)
  constant ALU_SRL  : alu_op_t := "1001";  -- b >> shamt, zero fill   (SRL, SRLV)
  constant ALU_SRA  : alu_op_t := "1010";  -- b >> shamt, sign fill   (SRA, SRAV)
  constant ALU_LUI  : alu_op_t := "1011";  -- b(15:0) & x"0000"       (LUI)

end package mipsy_pkg;
