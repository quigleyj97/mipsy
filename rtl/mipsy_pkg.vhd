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

  subtype result_src_t is std_ulogic_vector(2 downto 0);
  constant RES_ALU  : result_src_t := "000";
  constant RES_MEM  : result_src_t := "001";
  constant RES_LINK : result_src_t := "010";
  constant RES_HI   : result_src_t := "011";
  constant RES_LO   : result_src_t := "100";
  constant RES_COP0 : result_src_t := "101";

  subtype mem_op_t is std_ulogic_vector(3 downto 0);
  constant MEM_NONE : mem_op_t := "0000";
  constant MEM_LB   : mem_op_t := "0001";
  constant MEM_LBU  : mem_op_t := "0010";
  constant MEM_LH   : mem_op_t := "0011";
  constant MEM_LHU  : mem_op_t := "0100";
  constant MEM_LW   : mem_op_t := "0101";
  constant MEM_LWL  : mem_op_t := "0110";
  constant MEM_LWR  : mem_op_t := "0111";
  constant MEM_SB   : mem_op_t := "1001";
  constant MEM_SH   : mem_op_t := "1010";
  constant MEM_SW   : mem_op_t := "1011";
  constant MEM_SWL  : mem_op_t := "1100";
  constant MEM_SWR  : mem_op_t := "1101";

  subtype branch_op_t is std_ulogic_vector(2 downto 0);
  constant BR_NONE : branch_op_t := "000";
  constant BR_EQ   : branch_op_t := "001";
  constant BR_NE   : branch_op_t := "010";
  constant BR_LEZ  : branch_op_t := "011";
  constant BR_GTZ  : branch_op_t := "100";
  constant BR_LTZ  : branch_op_t := "101";
  constant BR_GEZ  : branch_op_t := "110";

  subtype jump_op_t is std_ulogic_vector(1 downto 0);
  constant JMP_NONE : jump_op_t := "00";
  constant JMP_IMM  : jump_op_t := "01";
  constant JMP_REG  : jump_op_t := "10";

  subtype md_op_t is std_ulogic_vector(2 downto 0);
  constant MD_NONE  : md_op_t := "000";
  constant MD_MULT  : md_op_t := "001";
  constant MD_MULTU : md_op_t := "010";
  constant MD_DIV   : md_op_t := "011";
  constant MD_DIVU  : md_op_t := "100";
  constant MD_MTHI  : md_op_t := "101";
  constant MD_MTLO  : md_op_t := "110";

  subtype exc_op_t is std_ulogic_vector(2 downto 0);
  constant EXC_NONE    : exc_op_t := "000";
  constant EXC_SYSCALL : exc_op_t := "001";
  constant EXC_BREAK   : exc_op_t := "010";
  constant EXC_RI      : exc_op_t := "011";
  constant EXC_CPU     : exc_op_t := "100";

  subtype cop0_op_t is std_ulogic_vector(1 downto 0);
  constant COP0_NONE : cop0_op_t := "00";
  constant COP0_MFC0 : cop0_op_t := "01";
  constant COP0_MTC0 : cop0_op_t := "10";
  constant COP0_RFE  : cop0_op_t := "11";

end package mipsy_pkg;
