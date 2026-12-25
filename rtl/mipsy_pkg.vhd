-- Types and constants shared across the mipsy datapath.
library ieee;
use ieee.std_logic_1164.all;

package mipsy_pkg is

  type processor_profile_t is (PROFILE_R2000, PROFILE_PLAYSTATION);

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
  constant RESULT_COP2   : result_source_t := "110";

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
  constant BRANCH_COPROCESSOR : branch_condition_t := "111";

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

  subtype cop0_operation_t is std_ulogic_vector(2 downto 0);
  constant COP0_NONE  : cop0_operation_t := "000";
  constant COP0_MFC0  : cop0_operation_t := "001";
  constant COP0_MTC0  : cop0_operation_t := "010";
  constant COP0_RFE   : cop0_operation_t := "011";
  constant COP0_TLBR  : cop0_operation_t := "100";
  constant COP0_TLBWI : cop0_operation_t := "101";
  constant COP0_TLBWR : cop0_operation_t := "110";
  constant COP0_TLBP  : cop0_operation_t := "111";

  subtype cop2_operation_t is std_ulogic_vector(2 downto 0);
  constant COP2_NONE    : cop2_operation_t := "000";
  constant COP2_READ    : cop2_operation_t := "001";
  constant COP2_WRITE   : cop2_operation_t := "010";
  constant COP2_ISSUE_COMMAND : cop2_operation_t := "011";
  constant COP2_LOAD    : cop2_operation_t := "100";
  constant COP2_STORE   : cop2_operation_t := "101";
  constant COP2_BRANCH  : cop2_operation_t := "110";

  subtype cop2_register_t is std_ulogic_vector(5 downto 0);

  subtype exception_code_t is std_ulogic_vector(4 downto 0);
  constant EXCEPTION_CODE_INTERRUPT            : exception_code_t := "00000";
  constant EXCEPTION_CODE_TLB_MODIFICATION     : exception_code_t := "00001";
  constant EXCEPTION_CODE_TLB_LOAD             : exception_code_t := "00010";
  constant EXCEPTION_CODE_TLB_STORE            : exception_code_t := "00011";
  constant EXCEPTION_CODE_ADDRESS_ERROR_LOAD   : exception_code_t := "00100";
  constant EXCEPTION_CODE_ADDRESS_ERROR_STORE  : exception_code_t := "00101";
  constant EXCEPTION_CODE_INSTRUCTION_BUS_ERROR : exception_code_t := "00110";
  constant EXCEPTION_CODE_DATA_BUS_ERROR       : exception_code_t := "00111";
  constant EXCEPTION_CODE_SYSCALL              : exception_code_t := "01000";
  constant EXCEPTION_CODE_BREAKPOINT           : exception_code_t := "01001";
  constant EXCEPTION_CODE_RESERVED_INSTRUCTION : exception_code_t := "01010";
  constant EXCEPTION_CODE_COPROCESSOR_UNUSABLE : exception_code_t := "01011";
  constant EXCEPTION_CODE_OVERFLOW             : exception_code_t := "01100";

  subtype cop0_register_t is std_ulogic_vector(4 downto 0);
  constant COP0_REGISTER_INDEX                           : cop0_register_t := "00000";
  constant COP0_REGISTER_RANDOM                          : cop0_register_t := "00001";
  constant COP0_REGISTER_ENTRY_LOW                       : cop0_register_t := "00010";
  constant COP0_REGISTER_BREAKPOINT_PROGRAM_COUNTER      : cop0_register_t := "00011";
  constant COP0_REGISTER_CONTEXT                         : cop0_register_t := "00100";
  constant COP0_REGISTER_BREAKPOINT_DATA_ADDRESS         : cop0_register_t := "00101";
  constant COP0_REGISTER_TARGET_ADDRESS                  : cop0_register_t := "00110";
  constant COP0_REGISTER_DEBUG_CONTROL                   : cop0_register_t := "00111";
  constant COP0_REGISTER_BAD_VIRTUAL_ADDRESS             : cop0_register_t := "01000";
  constant COP0_REGISTER_BREAKPOINT_DATA_ADDRESS_MASK    : cop0_register_t := "01001";
  constant COP0_REGISTER_ENTRY_HIGH                      : cop0_register_t := "01010";
  constant COP0_REGISTER_BREAKPOINT_PROGRAM_COUNTER_MASK : cop0_register_t := "01011";
  constant COP0_REGISTER_STATUS                          : cop0_register_t := "01100";
  constant COP0_REGISTER_CAUSE                           : cop0_register_t := "01101";
  constant COP0_REGISTER_EXCEPTION_PROGRAM_COUNTER       : cop0_register_t := "01110";
  constant COP0_REGISTER_PROCESSOR_ID                    : cop0_register_t := "01111";

  constant GENERAL_EXCEPTION_VECTOR : std_ulogic_vector(31 downto 0) := x"80000080";
  constant BOOT_EXCEPTION_VECTOR    : std_ulogic_vector(31 downto 0) := x"BFC00180";
  constant USER_TLB_MISS_VECTOR      : std_ulogic_vector(31 downto 0) := x"80000000";
  constant BOOT_USER_TLB_MISS_VECTOR : std_ulogic_vector(31 downto 0) := x"BFC00100";
  constant DEBUG_EXCEPTION_VECTOR      : std_ulogic_vector(31 downto 0) := x"80000040";
  constant BOOT_DEBUG_EXCEPTION_VECTOR : std_ulogic_vector(31 downto 0) := x"BFC00140";
  constant PROCESSOR_ID             : std_ulogic_vector(31 downto 0) := x"00000100";
  constant PLAYSTATION_PROCESSOR_ID : std_ulogic_vector(31 downto 0) := x"00000002";

end package mipsy_pkg;
