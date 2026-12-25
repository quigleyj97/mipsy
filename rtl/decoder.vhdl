library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_decoder is
    generic(
        PROFILE: processor_profile_t := PROFILE_R2000
    );
    port(
        instruction: in std_ulogic_vector(31 downto 0);
        alu_control: out alu_op_t;
        operand_b_is_immediate: out std_ulogic;
        shift_amount_from_rs: out std_ulogic;
        immediate: out std_ulogic_vector(31 downto 0);
        write_register: out std_ulogic_vector(4 downto 0);
        reads_rs: out std_ulogic;
        reads_rt: out std_ulogic;
        result_source: out result_source_t;
        memory_operation: out memory_operation_t;
        branch_condition: out branch_condition_t;
        jump_kind: out jump_kind_t;
        muldiv_operation: out muldiv_operation_t;
        trap_on_overflow: out std_ulogic;
        exception_kind: out exception_kind_t;
        cop0_operation: out cop0_operation_t;
        cop2_operation: out cop2_operation_t;
        cop2_register: out cop2_register_t
    );
end entity;

architecture rtl of mips_decoder is
    alias opcode_field is instruction(31 downto 26);
    alias rs is instruction(25 downto 21);
    alias rt is instruction(20 downto 16);
    alias rd is instruction(15 downto 11);
    alias function_field is instruction(5 downto 0);
    alias immediate_field is instruction(15 downto 0);

    constant RETURN_ADDRESS_REGISTER: std_ulogic_vector(4 downto 0) := "11111";
    constant HAS_TLB: boolean := PROFILE = PROFILE_R2000;

    signal sign_extended_immediate: std_ulogic_vector(31 downto 0);
    signal zero_extended_immediate: std_ulogic_vector(31 downto 0);
begin

    sign_extended_immediate <= std_ulogic_vector(resize(signed(immediate_field), 32));
    zero_extended_immediate <= x"0000" & immediate_field;

    process(all)
        procedure register_alu_operation(operation: alu_op_t; traps_on_overflow: std_ulogic := '0') is
        begin
            alu_control <= operation;
            write_register <= rd;
            reads_rs <= '1';
            reads_rt <= '1';
            trap_on_overflow <= traps_on_overflow;
        end procedure;

        procedure immediate_alu_operation(
            operation: alu_op_t;
            extended_immediate: std_ulogic_vector(31 downto 0);
            traps_on_overflow: std_ulogic := '0'
        ) is
        begin
            alu_control <= operation;
            operand_b_is_immediate <= '1';
            immediate <= extended_immediate;
            write_register <= rt;
            reads_rs <= '1';
            trap_on_overflow <= traps_on_overflow;
        end procedure;

        procedure shift(operation: alu_op_t; amount_from_rs: std_ulogic) is
        begin
            alu_control <= operation;
            shift_amount_from_rs <= amount_from_rs;
            write_register <= rd;
            reads_rs <= amount_from_rs;
            reads_rt <= '1';
        end procedure;

        procedure load(operation: memory_operation_t) is
        begin
            memory_operation <= operation;
            operand_b_is_immediate <= '1';
            write_register <= rt;
            result_source <= RESULT_MEMORY;
            reads_rs <= '1';
            if operation = MEMORY_LWL or operation = MEMORY_LWR then
                reads_rt <= '1';
            end if;
        end procedure;

        procedure store(operation: memory_operation_t) is
        begin
            memory_operation <= operation;
            operand_b_is_immediate <= '1';
            reads_rs <= '1';
            reads_rt <= '1';
        end procedure;

        procedure branch(condition: branch_condition_t; link: boolean := false) is
        begin
            branch_condition <= condition;
            reads_rs <= '1';
            if condition = BRANCH_EQ or condition = BRANCH_NE then
                reads_rt <= '1';
            end if;
            if link then
                write_register <= RETURN_ADDRESS_REGISTER;
                result_source <= RESULT_LINK;
            end if;
        end procedure;

        procedure reserved_instruction is
        begin
            exception_kind <= EXCEPTION_RESERVED_INSTRUCTION;
        end procedure;

        procedure tlb_operation(operation: cop0_operation_t) is
        begin
            if HAS_TLB then
                cop0_operation <= operation;
            else
                reserved_instruction;
            end if;
        end procedure;

        procedure coprocessor_unusable is
        begin
            exception_kind <= EXCEPTION_COPROCESSOR_UNUSABLE;
        end procedure;

        procedure cop2_instruction is
        begin
            if instruction(25) = '1' then
                cop2_operation <= COP2_ISSUE_COMMAND;
            else
                case rs is
                    when "00000" | "00010" =>
                        cop2_operation <= COP2_READ;
                        cop2_register <= rs(22) & rd;
                        write_register <= rt;
                        result_source <= RESULT_COP2;
                    when "00100" | "00110" =>
                        cop2_operation <= COP2_WRITE;
                        cop2_register <= rs(22) & rd;
                        reads_rt <= '1';
                    when "01000" =>
                        if rt = "00000" or rt = "00001" then
                            cop2_operation <= COP2_BRANCH;
                            branch_condition <= BRANCH_COPROCESSOR;
                        else
                            reserved_instruction;
                        end if;
                    when others => reserved_instruction;
                end case;
            end if;
        end procedure;

        procedure move_from_cop0 is
        begin
            if not HAS_TLB and (rd = COP0_REGISTER_INDEX or rd = COP0_REGISTER_RANDOM
                                or rd = COP0_REGISTER_ENTRY_LOW or rd = COP0_REGISTER_CONTEXT
                                or rd = COP0_REGISTER_ENTRY_HIGH) then
                reserved_instruction;
            elsif PROFILE = PROFILE_PLAYSTATION and unsigned(rd) >= 16 then
                write_register <= rt;
                result_source <= RESULT_COP0;
            else
                cop0_operation <= COP0_MFC0;
                write_register <= rt;
                result_source <= RESULT_COP0;
            end if;
        end procedure;
    begin
        alu_control <= ALU_ADD;
        operand_b_is_immediate <= '0';
        shift_amount_from_rs <= '0';
        immediate <= sign_extended_immediate;
        write_register <= "00000";
        reads_rs <= '0';
        reads_rt <= '0';
        result_source <= RESULT_ALU;
        memory_operation <= MEMORY_NONE;
        branch_condition <= BRANCH_NONE;
        jump_kind <= JUMP_NONE;
        muldiv_operation <= MULDIV_NONE;
        trap_on_overflow <= '0';
        exception_kind <= EXCEPTION_NONE;
        cop0_operation <= COP0_NONE;
        cop2_operation <= COP2_NONE;
        cop2_register <= (others => '0');

        case opcode_field is
            when "000000" =>
                case function_field is
                    when "000000" => shift(ALU_SLL, '0');
                    when "000010" => shift(ALU_SRL, '0');
                    when "000011" => shift(ALU_SRA, '0');
                    when "000100" => shift(ALU_SLL, '1');
                    when "000110" => shift(ALU_SRL, '1');
                    when "000111" => shift(ALU_SRA, '1');
                    when "001000" =>
                        jump_kind <= JUMP_REGISTER;
                        reads_rs <= '1';
                    when "001001" =>
                        jump_kind <= JUMP_REGISTER;
                        reads_rs <= '1';
                        write_register <= rd;
                        result_source <= RESULT_LINK;
                    when "001100" => exception_kind <= EXCEPTION_SYSCALL;
                    when "001101" => exception_kind <= EXCEPTION_BREAK;
                    when "010000" =>
                        write_register <= rd;
                        result_source <= RESULT_HI;
                    when "010001" =>
                        muldiv_operation <= MULDIV_MTHI;
                        reads_rs <= '1';
                    when "010010" =>
                        write_register <= rd;
                        result_source <= RESULT_LO;
                    when "010011" =>
                        muldiv_operation <= MULDIV_MTLO;
                        reads_rs <= '1';
                    when "011000" | "011001" | "011010" | "011011" =>
                        reads_rs <= '1';
                        reads_rt <= '1';
                        case function_field(1 downto 0) is
                            when "00" => muldiv_operation <= MULDIV_MULT;
                            when "01" => muldiv_operation <= MULDIV_MULTU;
                            when "10" => muldiv_operation <= MULDIV_DIV;
                            when others => muldiv_operation <= MULDIV_DIVU;
                        end case;
                    when "100000" => register_alu_operation(ALU_ADD, '1');
                    when "100001" => register_alu_operation(ALU_ADD);
                    when "100010" => register_alu_operation(ALU_SUB, '1');
                    when "100011" => register_alu_operation(ALU_SUB);
                    when "100100" => register_alu_operation(ALU_AND);
                    when "100101" => register_alu_operation(ALU_OR);
                    when "100110" => register_alu_operation(ALU_XOR);
                    when "100111" => register_alu_operation(ALU_NOR);
                    when "101010" => register_alu_operation(ALU_SLT);
                    when "101011" => register_alu_operation(ALU_SLTU);
                    when others => reserved_instruction;
                end case;

            when "000001" =>
                case rt is
                    when "10000" => branch(BRANCH_LTZ, true);
                    when "10001" => branch(BRANCH_GEZ, true);
                    when others =>
                        if rt(16) = '1' then
                            branch(BRANCH_GEZ);
                        else
                            branch(BRANCH_LTZ);
                        end if;
                end case;

            when "000010" =>
                jump_kind <= JUMP_IMMEDIATE;
            when "000011" =>
                jump_kind <= JUMP_IMMEDIATE;
                write_register <= RETURN_ADDRESS_REGISTER;
                result_source <= RESULT_LINK;

            when "000100" => branch(BRANCH_EQ);
            when "000101" => branch(BRANCH_NE);
            when "000110" => branch(BRANCH_LEZ);
            when "000111" => branch(BRANCH_GTZ);

            when "001000" => immediate_alu_operation(ALU_ADD, sign_extended_immediate, '1');
            when "001001" => immediate_alu_operation(ALU_ADD, sign_extended_immediate);
            when "001010" => immediate_alu_operation(ALU_SLT, sign_extended_immediate);
            when "001011" => immediate_alu_operation(ALU_SLTU, sign_extended_immediate);
            when "001100" => immediate_alu_operation(ALU_AND, zero_extended_immediate);
            when "001101" => immediate_alu_operation(ALU_OR, zero_extended_immediate);
            when "001110" => immediate_alu_operation(ALU_XOR, zero_extended_immediate);
            when "001111" =>
                immediate_alu_operation(ALU_LUI, zero_extended_immediate);
                reads_rs <= '0';

            when "010000" =>
                if instruction(25) = '1' then
                    case function_field is
                        when "000001" => tlb_operation(COP0_TLBR);
                        when "000010" => tlb_operation(COP0_TLBWI);
                        when "000110" => tlb_operation(COP0_TLBWR);
                        when "001000" => tlb_operation(COP0_TLBP);
                        when "010000" => cop0_operation <= COP0_RFE;
                        when others => reserved_instruction;
                    end case;
                else
                    case rs is
                        when "00000" => move_from_cop0;
                        when "00100" =>
                            cop0_operation <= COP0_MTC0;
                            reads_rt <= '1';
                        when others => reserved_instruction;
                    end case;
                end if;

            when "010001" | "010011"
               | "110001" | "110011"
               | "111001" | "111011" =>
                coprocessor_unusable;

            when "010010" =>
                if PROFILE = PROFILE_PLAYSTATION then
                    cop2_instruction;
                else
                    coprocessor_unusable;
                end if;

            when "110010" =>
                if PROFILE = PROFILE_PLAYSTATION then
                    memory_operation <= MEMORY_LW;
                    operand_b_is_immediate <= '1';
                    reads_rs <= '1';
                    cop2_operation <= COP2_LOAD;
                    cop2_register <= '0' & rt;
                else
                    coprocessor_unusable;
                end if;

            when "111010" =>
                if PROFILE = PROFILE_PLAYSTATION then
                    memory_operation <= MEMORY_SW;
                    operand_b_is_immediate <= '1';
                    reads_rs <= '1';
                    cop2_operation <= COP2_STORE;
                    cop2_register <= '0' & rt;
                else
                    coprocessor_unusable;
                end if;

            when "110000" | "111000" =>
                if PROFILE = PROFILE_PLAYSTATION then
                    coprocessor_unusable;
                else
                    reserved_instruction;
                end if;

            when "100000" => load(MEMORY_LB);
            when "100001" => load(MEMORY_LH);
            when "100010" => load(MEMORY_LWL);
            when "100011" => load(MEMORY_LW);
            when "100100" => load(MEMORY_LBU);
            when "100101" => load(MEMORY_LHU);
            when "100110" => load(MEMORY_LWR);
            when "101000" => store(MEMORY_SB);
            when "101001" => store(MEMORY_SH);
            when "101010" => store(MEMORY_SWL);
            when "101011" => store(MEMORY_SW);
            when "101110" => store(MEMORY_SWR);

            when others => reserved_instruction;
        end case;
    end process;

end architecture rtl;
