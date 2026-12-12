library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_core is
    generic(
        RESET_VECTOR: std_ulogic_vector(31 downto 0) := x"BFC00000";
        BIG_ENDIAN: boolean := true
    );
    port(
        clk: in std_ulogic;
        reset: in std_ulogic;
        instruction_address: out std_ulogic_vector(31 downto 0);
        instruction_data: in std_ulogic_vector(31 downto 0);
        data_address: out std_ulogic_vector(31 downto 0);
        data_read_enable: out std_ulogic;
        data_byte_enable: out std_ulogic_vector(3 downto 0);
        data_write_data: out std_ulogic_vector(31 downto 0);
        data_read_data: in std_ulogic_vector(31 downto 0)
    );
end entity;

architecture rtl of mips_core is
    subtype word_t is std_ulogic_vector(31 downto 0);
    subtype register_address_t is std_ulogic_vector(4 downto 0);

    type execute_stage_t is record
        valid: std_ulogic;
        pc: word_t;
        rs: register_address_t;
        rt: register_address_t;
        write_register: register_address_t;
        rs_value: word_t;
        rt_value: word_t;
        immediate: word_t;
        shift_amount: register_address_t;
        alu_control: alu_op_t;
        operand_b_is_immediate: std_ulogic;
        shift_amount_from_rs: std_ulogic;
        result_source: result_source_t;
        memory_operation: memory_operation_t;
        muldiv_operation: muldiv_operation_t;
    end record;

    constant EXECUTE_BUBBLE: execute_stage_t := (
        valid => '0',
        pc => (others => '0'),
        rs => (others => '0'),
        rt => (others => '0'),
        write_register => (others => '0'),
        rs_value => (others => '0'),
        rt_value => (others => '0'),
        immediate => (others => '0'),
        shift_amount => (others => '0'),
        alu_control => ALU_ADD,
        operand_b_is_immediate => '0',
        shift_amount_from_rs => '0',
        result_source => RESULT_ALU,
        memory_operation => MEMORY_NONE,
        muldiv_operation => MULDIV_NONE
    );

    type memory_stage_t is record
        valid: std_ulogic;
        pc: word_t;
        write_register: register_address_t;
        execute_result: word_t;
        rt_value: word_t;
        result_source: result_source_t;
        memory_operation: memory_operation_t;
    end record;

    constant MEMORY_BUBBLE: memory_stage_t := (
        valid => '0',
        pc => (others => '0'),
        write_register => (others => '0'),
        execute_result => (others => '0'),
        rt_value => (others => '0'),
        result_source => RESULT_ALU,
        memory_operation => MEMORY_NONE
    );

    type writeback_stage_t is record
        valid: std_ulogic;
        write_register: register_address_t;
        write_data: word_t;
    end record;

    constant WRITEBACK_BUBBLE: writeback_stage_t := (
        valid => '0',
        write_register => (others => '0'),
        write_data => (others => '0')
    );

    signal pc: word_t;
    signal pc_next: word_t;

    signal id_valid: std_ulogic;
    signal id_pc: word_t;
    signal id_instruction: word_t;

    alias id_rs is id_instruction(25 downto 21);
    alias id_rt is id_instruction(20 downto 16);
    alias id_shift_amount is id_instruction(10 downto 6);

    signal id_alu_control: alu_op_t;
    signal id_operand_b_is_immediate: std_ulogic;
    signal id_shift_amount_from_rs: std_ulogic;
    signal id_immediate: word_t;
    signal id_write_register: register_address_t;
    signal id_reads_rs: std_ulogic;
    signal id_reads_rt: std_ulogic;
    signal id_result_source: result_source_t;
    signal id_memory_operation: memory_operation_t;
    signal id_branch_condition: branch_condition_t;
    signal id_jump_kind: jump_kind_t;
    signal id_muldiv_operation: muldiv_operation_t;
    signal id_uses_hi_lo: boolean;

    signal regfile_rs_value: word_t;
    signal regfile_rt_value: word_t;
    signal id_rs_value: word_t;
    signal id_rt_value: word_t;
    signal id_needs_operands_now: boolean;
    signal id_stall: boolean;
    signal id_branch_taken: boolean;
    signal id_redirect: boolean;
    signal id_target: word_t;
    signal id_pc_plus_4: word_t;

    signal ex: execute_stage_t;
    signal ex_rs_value: word_t;
    signal ex_rt_value: word_t;
    signal ex_operand_b: word_t;
    signal ex_shift_control: register_address_t;
    signal ex_alu_result: word_t;
    signal ex_execute_result: word_t;
    signal ex_starts_muldiv: std_ulogic;
    signal muldiv_busy: std_ulogic;
    signal hi: word_t;
    signal lo: word_t;
    signal ex_byte_enable: std_ulogic_vector(3 downto 0);
    signal ex_address_error: std_ulogic;

    signal mem: memory_stage_t;
    signal mem_load_result: word_t;
    signal mem_result: word_t;

    signal wb: writeback_stage_t;

    function is_load(operation: memory_operation_t) return boolean is
    begin
        return operation /= MEMORY_NONE and operation(3) = '0';
    end function;

    function forward(
        register_address: register_address_t;
        register_value: word_t;
        stage_write_register: register_address_t;
        stage_write_data: word_t
    ) return word_t is
    begin
        if stage_write_register /= "00000" and stage_write_register = register_address then
            return stage_write_data;
        end if;
        return register_value;
    end function;
begin

    instruction_address <= pc_next;

    pc_next <= RESET_VECTOR when reset = '1' else
               pc when id_stall else
               id_target when id_redirect else
               std_ulogic_vector(unsigned(pc) + 4);

    process(clk)
    begin
        if rising_edge(clk) then
            pc <= pc_next;
            if reset = '1' then
                id_valid <= '0';
                id_pc <= (others => '0');
                id_instruction <= (others => '0');
            elsif not id_stall then
                id_valid <= '1';
                id_pc <= pc;
                id_instruction <= instruction_data;
            end if;
        end if;
    end process;

    u_decoder: entity work.mips_decoder
        port map(
            instruction => id_instruction,
            alu_control => id_alu_control,
            operand_b_is_immediate => id_operand_b_is_immediate,
            shift_amount_from_rs => id_shift_amount_from_rs,
            immediate => id_immediate,
            write_register => id_write_register,
            reads_rs => id_reads_rs,
            reads_rt => id_reads_rt,
            result_source => id_result_source,
            memory_operation => id_memory_operation,
            branch_condition => id_branch_condition,
            jump_kind => id_jump_kind,
            muldiv_operation => id_muldiv_operation,
            trap_on_overflow => open,
            exception_kind => open,
            cop0_operation => open
        );

    u_regfile: entity work.mips_regfile
        port map(
            clk => clk,
            read_addr_a => id_rs,
            read_addr_b => id_rt,
            read_data_a => regfile_rs_value,
            read_data_b => regfile_rt_value,
            write_enable => wb.valid,
            write_addr => wb.write_register,
            write_data => wb.write_data
        );

    id_rs_value <= forward(id_rs, regfile_rs_value, mem.write_register, mem_result);
    id_rt_value <= forward(id_rt, regfile_rt_value, mem.write_register, mem_result);

    id_needs_operands_now <= id_branch_condition /= BRANCH_NONE or id_jump_kind = JUMP_REGISTER;
    id_uses_hi_lo <= id_muldiv_operation /= MULDIV_NONE
                     or id_result_source = RESULT_HI or id_result_source = RESULT_LO;
    id_stall <= id_valid = '1' and (
                    (id_needs_operands_now and ex.write_register /= "00000"
                     and ((id_reads_rs = '1' and ex.write_register = id_rs)
                          or (id_reads_rt = '1' and ex.write_register = id_rt)))
                    or (id_uses_hi_lo and (muldiv_busy = '1' or ex.muldiv_operation /= MULDIV_NONE)));

    process(all)
    begin
        case id_branch_condition is
            when BRANCH_EQ => id_branch_taken <= id_rs_value = id_rt_value;
            when BRANCH_NE => id_branch_taken <= id_rs_value /= id_rt_value;
            when BRANCH_LEZ => id_branch_taken <= signed(id_rs_value) <= 0;
            when BRANCH_GTZ => id_branch_taken <= signed(id_rs_value) > 0;
            when BRANCH_LTZ => id_branch_taken <= id_rs_value(31) = '1';
            when BRANCH_GEZ => id_branch_taken <= id_rs_value(31) = '0';
            when others => id_branch_taken <= false;
        end case;
    end process;

    id_pc_plus_4 <= std_ulogic_vector(unsigned(id_pc) + 4);
    id_target <= id_rs_value when id_jump_kind = JUMP_REGISTER else
                 id_pc_plus_4(31 downto 28) & id_instruction(25 downto 0) & "00" when id_jump_kind = JUMP_IMMEDIATE else
                 std_ulogic_vector(unsigned(id_pc_plus_4) + unsigned(id_immediate(29 downto 0) & "00"));

    id_redirect <= id_valid = '1' and not id_stall and (id_jump_kind /= JUMP_NONE or id_branch_taken);

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' or id_valid = '0' or id_stall then
                ex <= EXECUTE_BUBBLE;
            else
                ex <= (
                    valid => '1',
                    pc => id_pc,
                    rs => id_rs,
                    rt => id_rt,
                    write_register => id_write_register,
                    rs_value => id_rs_value,
                    rt_value => id_rt_value,
                    immediate => id_immediate,
                    shift_amount => id_shift_amount,
                    alu_control => id_alu_control,
                    operand_b_is_immediate => id_operand_b_is_immediate,
                    shift_amount_from_rs => id_shift_amount_from_rs,
                    result_source => id_result_source,
                    memory_operation => id_memory_operation,
                    muldiv_operation => id_muldiv_operation
                );
            end if;
        end if;
    end process;

    ex_rs_value <= forward(ex.rs, ex.rs_value, mem.write_register, mem_result);
    ex_rt_value <= forward(ex.rt, ex.rt_value, mem.write_register, mem_result);
    ex_operand_b <= ex.immediate when ex.operand_b_is_immediate = '1' else ex_rt_value;
    ex_shift_control <= ex_rs_value(4 downto 0) when ex.shift_amount_from_rs = '1' else ex.shift_amount;

    u_alu: entity work.mips_alu
        port map(
            alu_control => ex.alu_control,
            shift_control => ex_shift_control,
            operand_a => ex_rs_value,
            operand_b => ex_operand_b,
            result => ex_alu_result,
            zero => open,
            overflow => open
        );

    u_store: entity work.mips_load_store
        generic map(BIG_ENDIAN => BIG_ENDIAN)
        port map(
            memory_operation => ex.memory_operation,
            byte_offset => ex_alu_result(1 downto 0),
            register_value => ex_rt_value,
            bus_read_data => (others => '0'),
            bus_byte_enable => ex_byte_enable,
            bus_write_data => data_write_data,
            load_result => open,
            address_error => ex_address_error
        );

    u_muldiv: entity work.mips_muldiv
        port map(
            clk => clk,
            reset => reset,
            start => ex_starts_muldiv,
            muldiv_operation => ex.muldiv_operation,
            rs_value => ex_rs_value,
            rt_value => ex_rt_value,
            busy => muldiv_busy,
            hi => hi,
            lo => lo
        );

    ex_starts_muldiv <= '1' when ex.valid = '1' and ex.muldiv_operation /= MULDIV_NONE else '0';

    with ex.result_source select ex_execute_result <=
        hi when RESULT_HI,
        lo when RESULT_LO,
        ex_alu_result when others;

    data_address <= ex_alu_result;
    data_read_enable <= '1' when ex.valid = '1' and is_load(ex.memory_operation) else '0';
    data_byte_enable <= ex_byte_enable when ex.valid = '1' and ex_address_error = '0' else "0000";

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' or ex.valid = '0' then
                mem <= MEMORY_BUBBLE;
            else
                mem <= (
                    valid => '1',
                    pc => ex.pc,
                    write_register => ex.write_register,
                    execute_result => ex_execute_result,
                    rt_value => ex_rt_value,
                    result_source => ex.result_source,
                    memory_operation => ex.memory_operation
                );
            end if;
        end if;
    end process;

    u_load: entity work.mips_load_store
        generic map(BIG_ENDIAN => BIG_ENDIAN)
        port map(
            memory_operation => mem.memory_operation,
            byte_offset => mem.execute_result(1 downto 0),
            register_value => mem.rt_value,
            bus_read_data => data_read_data,
            bus_byte_enable => open,
            bus_write_data => open,
            load_result => mem_load_result,
            address_error => open
        );

    with mem.result_source select mem_result <=
        mem_load_result when RESULT_MEMORY,
        std_ulogic_vector(unsigned(mem.pc) + 8) when RESULT_LINK,
        mem.execute_result when others;

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' or mem.valid = '0' then
                wb <= WRITEBACK_BUBBLE;
            else
                wb <= (valid => '1', write_register => mem.write_register, write_data => mem_result);
            end if;
        end if;
    end process;

end architecture rtl;
