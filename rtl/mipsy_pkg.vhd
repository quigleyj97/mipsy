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

  subtype result_source_t is std_ulogic_vector(2 downto 0);
  constant RESULT_ALU    : result_source_t := "000";
  constant RESULT_MEMORY : result_source_t := "001";
  constant RESULT_LINK   : result_source_t := "010";
  constant RESULT_HI     : result_source_t := "011";
  constant RESULT_LO     : result_source_t := "100";
  constant RESULT_COP0   : result_source_t := "101";

  subtype memory_operation_t is std_ulogic_vector(3 downto 0);
  constant MEMORY_NONE : memory_operation_t := "0000";
  constant MEMORY_LB   : memory_operation_t := "0001";
  constant MEMORY_LBU  : memory_operation_t := "0010";
  constant MEMORY_LH   : memory_operation_t := "0011";
  constant MEMORY_LHU  : memory_operation_t := "0100";
  constant MEMORY_LW   : memory_operation_t := "0101";
  constant MEMORY_LWL  : memory_operation_t := "0110";
  constant MEMORY_LWR  : memory_operation_t := "0111";
  constant MEMORY_SB   : memory_operation_t := "1001";
  constant MEMORY_SH   : memory_operation_t := "1010";
  constant MEMORY_SW   : memory_operation_t := "1011";
  constant MEMORY_SWL  : memory_operation_t := "1100";
  constant MEMORY_SWR  : memory_operation_t := "1101";

  subtype branch_condition_t is std_ulogic_vector(2 downto 0);
  constant BRANCH_NONE : branch_condition_t := "000";
  constant BRANCH_EQ   : branch_condition_t := "001";
  constant BRANCH_NE   : branch_condition_t := "010";
  constant BRANCH_LEZ  : branch_condition_t := "011";
  constant BRANCH_GTZ  : branch_condition_t := "100";
  constant BRANCH_LTZ  : branch_condition_t := "101";
  constant BRANCH_GEZ  : branch_condition_t := "110";

  subtype jump_kind_t is std_ulogic_vector(1 downto 0);
  constant JUMP_NONE      : jump_kind_t := "00";
  constant JUMP_IMMEDIATE : jump_kind_t := "01";
  constant JUMP_REGISTER  : jump_kind_t := "10";

  subtype muldiv_operation_t is std_ulogic_vector(2 downto 0);
  constant MULDIV_NONE  : muldiv_operation_t := "000";
  constant MULDIV_MULT  : muldiv_operation_t := "001";
  constant MULDIV_MULTU : muldiv_operation_t := "010";
  constant MULDIV_DIV   : muldiv_operation_t := "011";
  constant MULDIV_DIVU  : muldiv_operation_t := "100";
  constant MULDIV_MTHI  : muldiv_operation_t := "101";
  constant MULDIV_MTLO  : muldiv_operation_t := "110";

  subtype exception_kind_t is std_ulogic_vector(2 downto 0);
  constant EXCEPTION_NONE                 : exception_kind_t := "000";
  constant EXCEPTION_SYSCALL              : exception_kind_t := "001";
  constant EXCEPTION_BREAK                : exception_kind_t := "010";
  constant EXCEPTION_RESERVED_INSTRUCTION : exception_kind_t := "011";
  constant EXCEPTION_COPROCESSOR_UNUSABLE : exception_kind_t := "100";

  subtype cop0_operation_t is std_ulogic_vector(1 downto 0);
  constant COP0_NONE : cop0_operation_t := "00";
  constant COP0_MFC0 : cop0_operation_t := "01";
  constant COP0_MTC0 : cop0_operation_t := "10";
  constant COP0_RFE  : cop0_operation_t := "11";

end package mipsy_pkg;
