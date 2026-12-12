library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_decoder is
    port(
        instruction: in std_ulogic_vector(31 downto 0);
        alu_control: out alu_op_t;
        operand_b_is_immediate: out std_ulogic;
        shift_amount_from_rs: out std_ulogic;
        immediate: out std_ulogic_vector(31 downto 0);
        write_register: out std_ulogic_vector(4 downto 0);
        reads_rs: out std_ulogic;
        reads_rt: out std_ulogic;
        result_source: out result_src_t;
        memory_operation: out mem_op_t;
        branch_condition: out branch_op_t;
        jump_kind: out jump_op_t;
        muldiv_operation: out md_op_t;
        trap_on_overflow: out std_ulogic;
        exception_kind: out exc_op_t;
        cop0_operation: out cop0_op_t
    );
end entity;

architecture rtl of mips_decoder is
    alias opcode is instruction(31 downto 26);
    alias rs is instruction(25 downto 21);
    alias rt is instruction(20 downto 16);
    alias rd is instruction(15 downto 11);
    alias funct is instruction(5 downto 0);
    alias imm16 is instruction(15 downto 0);

    constant R31: std_ulogic_vector(4 downto 0) := "11111";

    signal sign_ext: std_ulogic_vector(31 downto 0);
    signal zero_ext: std_ulogic_vector(31 downto 0);
begin

    sign_ext <= std_ulogic_vector(resize(signed(imm16), 32));
    zero_ext <= x"0000" & imm16;

    process(all)
        procedure alu_r(op: alu_op_t; ovf: std_ulogic := '0') is
        begin
            alu_control <= op;
            write_register <= rd;
            reads_rs <= '1';
            reads_rt <= '1';
            trap_on_overflow <= ovf;
        end procedure;

        procedure alu_i(op: alu_op_t; value: std_ulogic_vector(31 downto 0); ovf: std_ulogic := '0') is
        begin
            alu_control <= op;
            operand_b_is_immediate <= '1';
            immediate <= value;
            write_register <= rt;
            reads_rs <= '1';
            trap_on_overflow <= ovf;
        end procedure;

        procedure shift(op: alu_op_t; variable_amount: std_ulogic) is
        begin
            alu_control <= op;
            shift_amount_from_rs <= variable_amount;
            write_register <= rd;
            reads_rs <= variable_amount;
            reads_rt <= '1';
        end procedure;

        procedure load(op: mem_op_t) is
        begin
            memory_operation <= op;
            operand_b_is_immediate <= '1';
            write_register <= rt;
            result_source <= RES_MEM;
            reads_rs <= '1';
            if op = MEM_LWL or op = MEM_LWR then
                reads_rt <= '1';
            end if;
        end procedure;

        procedure store(op: mem_op_t) is
        begin
            memory_operation <= op;
            operand_b_is_immediate <= '1';
            reads_rs <= '1';
            reads_rt <= '1';
        end procedure;

        procedure branch(op: branch_op_t; link: boolean := false) is
        begin
            branch_condition <= op;
            reads_rs <= '1';
            if op = BR_EQ or op = BR_NE then
                reads_rt <= '1';
            end if;
            if link then
                write_register <= R31;
                result_source <= RES_LINK;
            end if;
        end procedure;

        procedure reserved is
        begin
            exception_kind <= EXC_RI;
        end procedure;
    begin
        alu_control <= ALU_ADD;
        operand_b_is_immediate <= '0';
        shift_amount_from_rs <= '0';
        immediate <= sign_ext;
        write_register <= "00000";
        reads_rs <= '0';
        reads_rt <= '0';
        result_source <= RES_ALU;
        memory_operation <= MEM_NONE;
        branch_condition <= BR_NONE;
        jump_kind <= JMP_NONE;
        muldiv_operation <= MD_NONE;
        trap_on_overflow <= '0';
        exception_kind <= EXC_NONE;
        cop0_operation <= COP0_NONE;

        case opcode is
            when "000000" =>
                case funct is
                    when "000000" => shift(ALU_SLL, '0');
                    when "000010" => shift(ALU_SRL, '0');
                    when "000011" => shift(ALU_SRA, '0');
                    when "000100" => shift(ALU_SLL, '1');
                    when "000110" => shift(ALU_SRL, '1');
                    when "000111" => shift(ALU_SRA, '1');
                    when "001000" =>
                        jump_kind <= JMP_REG;
                        reads_rs <= '1';
                    when "001001" =>
                        jump_kind <= JMP_REG;
                        reads_rs <= '1';
                        write_register <= rd;
                        result_source <= RES_LINK;
                    when "001100" => exception_kind <= EXC_SYSCALL;
                    when "001101" => exception_kind <= EXC_BREAK;
                    when "010000" =>
                        write_register <= rd;
                        result_source <= RES_HI;
                    when "010001" =>
                        muldiv_operation <= MD_MTHI;
                        reads_rs <= '1';
                    when "010010" =>
                        write_register <= rd;
                        result_source <= RES_LO;
                    when "010011" =>
                        muldiv_operation <= MD_MTLO;
                        reads_rs <= '1';
                    when "011000" | "011001" | "011010" | "011011" =>
                        reads_rs <= '1';
                        reads_rt <= '1';
                        case funct(1 downto 0) is
                            when "00" => muldiv_operation <= MD_MULT;
                            when "01" => muldiv_operation <= MD_MULTU;
                            when "10" => muldiv_operation <= MD_DIV;
                            when others => muldiv_operation <= MD_DIVU;
                        end case;
                    when "100000" => alu_r(ALU_ADD, '1');
                    when "100001" => alu_r(ALU_ADD);
                    when "100010" => alu_r(ALU_SUB, '1');
                    when "100011" => alu_r(ALU_SUB);
                    when "100100" => alu_r(ALU_AND);
                    when "100101" => alu_r(ALU_OR);
                    when "100110" => alu_r(ALU_XOR);
                    when "100111" => alu_r(ALU_NOR);
                    when "101010" => alu_r(ALU_SLT);
                    when "101011" => alu_r(ALU_SLTU);
                    when others => reserved;
                end case;

            when "000001" =>
                case rt is
                    when "00000" => branch(BR_LTZ);
                    when "00001" => branch(BR_GEZ);
                    when "10000" => branch(BR_LTZ, true);
                    when "10001" => branch(BR_GEZ, true);
                    when others => reserved;
                end case;

            when "000010" =>
                jump_kind <= JMP_IMM;
            when "000011" =>
                jump_kind <= JMP_IMM;
                write_register <= R31;
                result_source <= RES_LINK;

            when "000100" => branch(BR_EQ);
            when "000101" => branch(BR_NE);
            when "000110" => branch(BR_LEZ);
            when "000111" => branch(BR_GTZ);

            when "001000" => alu_i(ALU_ADD, sign_ext, '1');
            when "001001" => alu_i(ALU_ADD, sign_ext);
            when "001010" => alu_i(ALU_SLT, sign_ext);
            when "001011" => alu_i(ALU_SLTU, sign_ext);
            when "001100" => alu_i(ALU_AND, zero_ext);
            when "001101" => alu_i(ALU_OR, zero_ext);
            when "001110" => alu_i(ALU_XOR, zero_ext);
            when "001111" =>
                alu_i(ALU_LUI, zero_ext);
                reads_rs <= '0';

            when "010000" =>
                if instruction(25) = '1' then
                    if funct = "010000" then
                        cop0_operation <= COP0_RFE;
                    else
                        reserved;
                    end if;
                else
                    case rs is
                        when "00000" =>
                            cop0_operation <= COP0_MFC0;
                            write_register <= rt;
                            result_source <= RES_COP0;
                        when "00100" =>
                            cop0_operation <= COP0_MTC0;
                            reads_rt <= '1';
                        when others => reserved;
                    end case;
                end if;

            when "010001" | "010010" | "010011"
               | "110001" | "110010" | "110011"
               | "111001" | "111010" | "111011" =>
                exception_kind <= EXC_CPU;

            when "100000" => load(MEM_LB);
            when "100001" => load(MEM_LH);
            when "100010" => load(MEM_LWL);
            when "100011" => load(MEM_LW);
            when "100100" => load(MEM_LBU);
            when "100101" => load(MEM_LHU);
            when "100110" => load(MEM_LWR);
            when "101000" => store(MEM_SB);
            when "101001" => store(MEM_SH);
            when "101010" => store(MEM_SWL);
            when "101011" => store(MEM_SW);
            when "101110" => store(MEM_SWR);

            when others => reserved;
        end case;
    end process;

end architecture rtl;
