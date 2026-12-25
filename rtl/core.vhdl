library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_core is
    generic(
        RESET_VECTOR: std_ulogic_vector(31 downto 0) := x"BFC00000";
        BIG_ENDIAN: boolean := true;
        PROFILE: processor_profile_t := PROFILE_R2000
    );
    port(
        clk: in std_ulogic;
        reset: in std_ulogic;
        instruction_address: out std_ulogic_vector(31 downto 0);
        instruction_read_enable: out std_ulogic;
        instruction_cacheable: out std_ulogic;
        instruction_data: in std_ulogic_vector(31 downto 0);
        instruction_bus_error: in std_ulogic;
        instruction_wait: in std_ulogic := '0';
        data_address: out std_ulogic_vector(31 downto 0);
        data_cacheable: out std_ulogic;
        data_isolated: out std_ulogic;
        data_read_enable: out std_ulogic;
        data_byte_enable: out std_ulogic_vector(3 downto 0);
        data_write_data: out std_ulogic_vector(31 downto 0);
        data_read_data: in std_ulogic_vector(31 downto 0);
        data_bus_error: in std_ulogic;
        data_wait: in std_ulogic := '0';
        hardware_interrupts: in std_ulogic_vector(5 downto 0);
        cop2_read_address: out cop2_register_t;
        cop2_read_data: in std_ulogic_vector(31 downto 0) := (others => '0');
        cop2_write_enable: out std_ulogic;
        cop2_write_address: out cop2_register_t;
        cop2_write_data: out std_ulogic_vector(31 downto 0);
        cop2_command_enable: out std_ulogic;
        cop2_command: out std_ulogic_vector(24 downto 0);
        cop2_busy: in std_ulogic := '0'
    );
end entity;

architecture rtl of mips_core is
    constant HAS_TLB: boolean := PROFILE = PROFILE_R2000;
    constant FORWARDS_ISOLATED_ACCESSES: boolean := PROFILE = PROFILE_PLAYSTATION;

    subtype word_t is std_ulogic_vector(31 downto 0);
    subtype register_address_t is std_ulogic_vector(4 downto 0);

    type execute_stage_t is record
        valid: std_ulogic;
        pc: word_t;
        write_register: register_address_t;
        rs_value: word_t;
        rt_value: word_t;
        rs_from_memory: std_ulogic;
        rt_from_memory: std_ulogic;
        rs_from_writeback: std_ulogic;
        rt_from_writeback: std_ulogic;
        rs_from_load_delay: std_ulogic;
        rt_from_load_delay: std_ulogic;
        immediate: word_t;
        shift_amount: register_address_t;
        alu_control: alu_op_t;
        operand_b_is_immediate: std_ulogic;
        shift_amount_from_rs: std_ulogic;
        result_source: result_source_t;
        memory_operation: memory_operation_t;
        muldiv_operation: muldiv_operation_t;
        in_delay_slot: std_ulogic;
        delay_slot_branch_taken: std_ulogic;
        delay_slot_branch_target: word_t;
        fetch_tlb_exception: std_ulogic;
        fetch_tlb_refill: std_ulogic;
        fetch_tlb_multiple_match: std_ulogic;
        fetch_bus_error: std_ulogic;
        trap_on_overflow: std_ulogic;
        exception_kind: exception_kind_t;
        cop0_operation: cop0_operation_t;
        cop0_register: cop0_register_t;
        coprocessor_number: std_ulogic_vector(1 downto 0);
        cop2_operation: cop2_operation_t;
        cop2_register: cop2_register_t;
        cop2_command: std_ulogic_vector(24 downto 0);
    end record;

    constant EXECUTE_BUBBLE: execute_stage_t := (
        valid => '0',
        pc => (others => '0'),
        write_register => (others => '0'),
        rs_value => (others => '0'),
        rt_value => (others => '0'),
        rs_from_memory => '0',
        rt_from_memory => '0',
        rs_from_writeback => '0',
        rt_from_writeback => '0',
        rs_from_load_delay => '0',
        rt_from_load_delay => '0',
        immediate => (others => '0'),
        shift_amount => (others => '0'),
        alu_control => ALU_ADD,
        operand_b_is_immediate => '0',
        shift_amount_from_rs => '0',
        result_source => RESULT_ALU,
        memory_operation => MEMORY_NONE,
        muldiv_operation => MULDIV_NONE,
        in_delay_slot => '0',
        delay_slot_branch_taken => '0',
        delay_slot_branch_target => (others => '0'),
        fetch_tlb_exception => '0',
        fetch_tlb_refill => '0',
        fetch_tlb_multiple_match => '0',
        fetch_bus_error => '0',
        trap_on_overflow => '0',
        exception_kind => EXCEPTION_NONE,
        cop0_operation => COP0_NONE,
        cop0_register => (others => '0'),
        coprocessor_number => "00",
        cop2_operation => COP2_NONE,
        cop2_register => (others => '0'),
        cop2_command => (others => '0')
    );

    type memory_stage_t is record
        valid: std_ulogic;
        pc: word_t;
        in_delay_slot: std_ulogic;
        delay_slot_branch_taken: std_ulogic;
        delay_slot_branch_target: word_t;
        isolation_blocks_data_bus: std_ulogic;
        write_register: register_address_t;
        execute_result: word_t;
        rt_value: word_t;
        memory_operation: memory_operation_t;
        cop2_operation: cop2_operation_t;
        cop2_register: cop2_register_t;
    end record;

    constant MEMORY_BUBBLE: memory_stage_t := (
        valid => '0',
        pc => (others => '0'),
        in_delay_slot => '0',
        delay_slot_branch_taken => '0',
        delay_slot_branch_target => (others => '0'),
        isolation_blocks_data_bus => '0',
        write_register => (others => '0'),
        execute_result => (others => '0'),
        rt_value => (others => '0'),
        memory_operation => MEMORY_NONE,
        cop2_operation => COP2_NONE,
        cop2_register => (others => '0')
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

    signal pipeline_hold: boolean;
    signal instruction_request: std_ulogic;
    signal fetch_translation_missing: boolean;
    signal instruction_response_pending: std_ulogic;
    signal instruction_response_held: std_ulogic;
    signal held_instruction: word_t;
    signal held_instruction_bus_error: std_ulogic;
    signal fetched_instruction: word_t;
    signal fetched_instruction_bus_error: std_ulogic;
    signal instruction_available: std_ulogic;
    signal data_request: std_ulogic;
    signal data_response_pending: std_ulogic;
    signal data_response_held: std_ulogic;
    signal held_read_data: word_t;
    signal held_data_bus_error: std_ulogic;
    signal response_read_data: word_t;
    signal response_bus_error: std_ulogic;

    signal pc: word_t;
    signal pc_next: word_t;
    signal fetch_address: word_t;
    signal fetch_physical_address: word_t;
    signal next_fetch_tlb_exception: std_ulogic;
    signal next_fetch_tlb_refill: std_ulogic;
    signal next_fetch_tlb_multiple_match: std_ulogic;
    signal fetch_tlb_exception: std_ulogic;
    signal fetch_tlb_refill: std_ulogic;
    signal fetch_tlb_multiple_match: std_ulogic;
    signal instruction_translation_pending: std_ulogic;
    signal fetch_frame: std_ulogic_vector(19 downto 0);
    signal fetch_noncacheable: std_ulogic;
    signal micro_tlb_flush: std_ulogic;
    signal micro_tlb_hit: std_ulogic;
    signal micro_tlb_frame: std_ulogic_vector(19 downto 0);
    signal micro_tlb_noncacheable: std_ulogic;
    signal micro_tlb_fill_enable: std_ulogic;
    signal instruction_lookup_page: std_ulogic_vector(19 downto 0);
    signal instruction_lookup_hit: std_ulogic;
    signal instruction_lookup_multiple_match: std_ulogic;
    signal instruction_lookup_entry_low: word_t;

    signal id_valid: std_ulogic;
    signal id_pc: word_t;
    signal id_instruction: word_t;
    signal id_in_delay_slot: std_ulogic;
    signal id_delay_slot_branch_taken: std_ulogic;
    signal id_delay_slot_branch_target: word_t;
    signal id_fetch_tlb_exception: std_ulogic;
    signal id_fetch_tlb_refill: std_ulogic;
    signal id_fetch_tlb_multiple_match: std_ulogic;
    signal id_fetch_bus_error: std_ulogic;

    alias id_rs is id_instruction(25 downto 21);
    alias id_rt is id_instruction(20 downto 16);
    alias id_shift_amount is id_instruction(10 downto 6);
    alias id_cop0_register is id_instruction(15 downto 11);
    alias id_coprocessor_number is id_instruction(27 downto 26);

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
    signal id_trap_on_overflow: std_ulogic;
    signal id_exception_kind: exception_kind_t;
    signal id_cop0_operation: cop0_operation_t;
    signal id_cop2_operation: cop2_operation_t;
    signal id_cop2_register: cop2_register_t;
    signal id_reads_cop2: boolean;
    signal id_accesses_cop2: boolean;
    signal id_is_control_transfer: std_ulogic;

    signal regfile_rs_value: word_t;
    signal regfile_rt_value: word_t;
    signal id_rs_value: word_t;
    signal id_rt_value: word_t;
    signal id_needs_operands_now: boolean;
    signal id_reads_register_written_by_execute: boolean;
    signal id_reads_load_in_memory: boolean;
    signal id_merges_pending_load: boolean;
    signal id_is_unaligned_load: std_ulogic;
    signal id_rs_operand: word_t;
    signal id_rt_operand: word_t;
    signal ex_rt_current_value: word_t;
    signal id_load_delay_register: register_address_t;
    signal ex_result_delayed: boolean;
    signal load_delay_valid: std_ulogic;
    signal load_delay_register: register_address_t;
    signal load_delay_value: word_t;
    signal id_stall: boolean;
    signal id_branch_taken: boolean;
    signal id_redirect: boolean;
    signal id_target: word_t;
    signal id_pc_plus_4: word_t;

    signal ex: execute_stage_t;
    signal ex_rs_value: word_t;
    signal ex_rt_value: word_t;
    signal ex_store_value: word_t;
    signal ex_interrupted_command: boolean;
    signal ex_operand_b: word_t;
    signal ex_shift_control: register_address_t;
    signal ex_data_address: word_t;
    signal ex_alu_result: word_t;
    signal ex_execute_result: word_t;
    signal ex_starts_muldiv: std_ulogic;
    signal muldiv_busy: std_ulogic;
    signal hi: word_t;
    signal lo: word_t;
    signal ex_byte_enable: std_ulogic_vector(3 downto 0);
    signal ex_address_error: std_ulogic;
    signal ex_alu_overflow: std_ulogic;
    signal ex_fetch_address_error: boolean;
    signal ex_data_address_error: boolean;
    signal ex_exception: boolean;
    signal ex_early_exception: boolean;
    signal ex_early_commits: std_ulogic;
    signal ex_exception_code: exception_code_t;
    signal ex_exception_coprocessor: std_ulogic_vector(1 downto 0);
    signal ex_bad_virtual_address_valid: std_ulogic;
    signal ex_bad_virtual_address: word_t;
    signal ex_exception_instruction_address: word_t;
    signal ex_exception_in_delay_slot: std_ulogic;
    signal ex_exception_branch_taken: std_ulogic;
    signal ex_exception_branch_target: word_t;
    signal ex_exception_program_counter: word_t;
    signal ex_exception_tlb_multiple_match: std_ulogic;
    signal ex_isolated_load: std_ulogic;
    signal ex_commits: std_ulogic;
    signal ex_exception_taken: std_ulogic;
    signal ex_exception_refill: boolean;
    signal ex_exception_debug_vector: boolean;
    signal instruction_breakpoint_trap: std_ulogic;
    signal data_breakpoint_trap: std_ulogic;
    signal breakpoint_data_read: std_ulogic;
    signal breakpoint_data_write: std_ulogic;
    signal breakpoint_record: std_ulogic;
    signal ex_is_store: boolean;
    signal ex_data_mapped: boolean;
    signal ex_data_tlb_exception: boolean;
    signal ex_data_tlb_modification: boolean;
    signal data_lookup_page: std_ulogic_vector(19 downto 0);
    signal data_lookup_hit: std_ulogic;
    signal data_lookup_multiple_match: std_ulogic;
    signal data_lookup_entry_low: word_t;
    signal exception_vector: word_t;

    signal cop0_read_data: word_t;
    signal interrupt_requested: std_ulogic;
    signal cache_isolated: std_ulogic;
    signal isolation_blocks_data_bus: std_ulogic;
    signal tlb_shutdown: std_ulogic;
    signal kernel_mode: std_ulogic;
    signal cop0_usable: std_ulogic;
    signal cop2_usable: std_ulogic;
    signal boot_exception_vectors: std_ulogic;
    signal entry_high: word_t;
    signal entry_low: word_t;
    signal process_id_write_enable: std_ulogic;
    signal tlb_index: std_ulogic_vector(5 downto 0);
    signal tlb_write_enable: std_ulogic;
    signal tlb_write_index: std_ulogic_vector(5 downto 0);
    signal tlb_read_entry_high: word_t;
    signal tlb_read_entry_low: word_t;
    signal probe_hit: std_ulogic;
    signal probe_multiple_match: std_ulogic;
    signal probe_index: std_ulogic_vector(5 downto 0);

    signal mem: memory_stage_t;
    signal mem_is_load: boolean;
    signal mem_bus_error: boolean;
    signal mem_read_data: word_t;
    signal mem_load_result: word_t;
    signal mem_result: word_t;
    signal mem_cop2_load_commits: boolean;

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

    function is_mapped(address: word_t) return boolean is
    begin
        return HAS_TLB and (address(31) = '0' or address(30) = '1');
    end function;

    function unmapped_physical_address(address: word_t) return word_t is
    begin
        if HAS_TLB or address(31 downto 30) = "10" then
            return "000" & address(28 downto 0);
        end if;
        return address;
    end function;

    function translated_address(address: word_t; page_frame_number: std_ulogic_vector(19 downto 0)) return word_t is
    begin
        if is_mapped(address) then
            return page_frame_number & address(11 downto 0);
        end if;
        return unmapped_physical_address(address);
    end function;

    function cacheable(address: word_t; noncacheable_page: std_ulogic) return std_ulogic is
    begin
        if is_mapped(address) then
            return not noncacheable_page;
        elsif address(31) = '0' then
            return '1';
        elsif address(30) = '1' or address(29) = '1' then
            return '0';
        end if;
        return '1';
    end function;

    function matches(register_address: register_address_t; stage_write_register: register_address_t) return std_ulogic is
    begin
        if stage_write_register /= "00000" and stage_write_register = register_address then
            return '1';
        end if;
        return '0';
    end function;
begin

    pipeline_hold <= instruction_wait = '1' or data_wait = '1';

    fetch_translation_missing <= reset = '0' and not ex_exception and instruction_translation_pending = '0'
                                 and is_mapped(fetch_address) and micro_tlb_hit = '0';
    instruction_request <= '0' when pipeline_hold or fetch_translation_missing else '1';
    instruction_read_enable <= instruction_request;
    instruction_available <= instruction_response_pending or instruction_response_held;
    fetched_instruction <= held_instruction when instruction_response_held = '1' else instruction_data;
    fetched_instruction_bus_error <= held_instruction_bus_error when instruction_response_held = '1' else
                                     instruction_bus_error;

    response_read_data <= held_read_data when data_response_held = '1' else data_read_data;
    response_bus_error <= held_data_bus_error when data_response_held = '1' else data_bus_error;

    process(clk)
    begin
        if rising_edge(clk) then
            if instruction_request = '1' then
                instruction_response_pending <= '1';
            elsif instruction_wait = '0' then
                instruction_response_pending <= '0';
            end if;
            if reset = '1' or not pipeline_hold then
                instruction_response_held <= '0';
            elsif instruction_response_pending = '1' and instruction_wait = '0' then
                instruction_response_held <= '1';
                held_instruction <= instruction_data;
                held_instruction_bus_error <= instruction_bus_error;
            end if;
            if data_request = '1' then
                data_response_pending <= '1';
            elsif data_wait = '0' then
                data_response_pending <= '0';
            end if;
            if reset = '1' or not pipeline_hold then
                data_response_held <= '0';
            elsif data_response_pending = '1' and data_wait = '0' then
                data_response_held <= '1';
                held_read_data <= data_read_data;
                held_data_bus_error <= data_bus_error;
            end if;
        end if;
    end process;

    fetch_address <= pc when id_stall else
                     id_target when id_redirect else
                     std_ulogic_vector(unsigned(pc) + 4);

    pc_next <= RESET_VECTOR when reset = '1' else
               exception_vector when ex_exception else
               fetch_address;

    instruction_lookup_page <= pc(31 downto 12);
    fetch_frame <= instruction_lookup_entry_low(31 downto 12) when instruction_translation_pending = '1' else
                   micro_tlb_frame;
    fetch_noncacheable <= instruction_lookup_entry_low(11) when instruction_translation_pending = '1' else
                          micro_tlb_noncacheable;
    fetch_physical_address <= translated_address(fetch_address, fetch_frame);
    instruction_address <= unmapped_physical_address(RESET_VECTOR) when reset = '1' else
                           unmapped_physical_address(exception_vector) when ex_exception else
                           fetch_physical_address;
    instruction_cacheable <= cacheable(RESET_VECTOR, '0') when reset = '1' else
                             cacheable(exception_vector, '0') when ex_exception else
                             cacheable(fetch_address, fetch_noncacheable);

    next_fetch_tlb_exception <= '1' when reset = '0' and not ex_exception and instruction_translation_pending = '1'
                                         and (instruction_lookup_hit = '0' or instruction_lookup_entry_low(9) = '0')
                                else '0';
    next_fetch_tlb_refill <= '1' when instruction_lookup_hit = '0' and fetch_address(31) = '0' else '0';
    next_fetch_tlb_multiple_match <= instruction_lookup_multiple_match;

    micro_tlb_flush <= reset or tlb_write_enable or process_id_write_enable;
    micro_tlb_fill_enable <= instruction_translation_pending and instruction_lookup_hit
                             and instruction_lookup_entry_low(9) when not pipeline_hold else '0';


    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' or not pipeline_hold then
                pc <= pc_next;
                if reset = '1' or ex_exception or instruction_translation_pending = '1' then
                    instruction_translation_pending <= '0';
                elsif is_mapped(fetch_address) and micro_tlb_hit = '0' then
                    instruction_translation_pending <= '1';
                end if;
                fetch_tlb_exception <= next_fetch_tlb_exception;
                fetch_tlb_refill <= next_fetch_tlb_refill;
                fetch_tlb_multiple_match <= next_fetch_tlb_multiple_match;
            end if;
            if reset = '1' then
                id_pc <= (others => '0');
                id_instruction <= (others => '0');
            elsif not pipeline_hold and not id_stall then
                id_pc <= pc;
                id_instruction <= fetched_instruction;
            end if;
            if reset = '1' or (ex_exception and not pipeline_hold) then
                id_valid <= '0';
                id_in_delay_slot <= '0';
                id_delay_slot_branch_taken <= '0';
                id_fetch_tlb_exception <= '0';
                id_fetch_tlb_refill <= '0';
                id_fetch_tlb_multiple_match <= '0';
                id_fetch_bus_error <= '0';
            elsif not pipeline_hold and not id_stall then
                id_valid <= '1';
                id_in_delay_slot <= id_valid and id_is_control_transfer;
                id_delay_slot_branch_taken <= '1' when id_redirect else '0';
                id_delay_slot_branch_target <= id_target;
                id_fetch_tlb_exception <= fetch_tlb_exception;
                id_fetch_tlb_refill <= fetch_tlb_refill;
                id_fetch_tlb_multiple_match <= fetch_tlb_multiple_match;
                id_fetch_bus_error <= fetched_instruction_bus_error;
            end if;
        end if;
    end process;

    u_decoder: entity work.mips_decoder
        generic map(PROFILE => PROFILE)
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
            trap_on_overflow => id_trap_on_overflow,
            exception_kind => id_exception_kind,
            cop0_operation => id_cop0_operation,
            cop2_operation => id_cop2_operation,
            cop2_register => id_cop2_register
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

    id_rs_value <= forward(id_rs, regfile_rs_value, mem.write_register, mem.execute_result);
    id_rt_value <= forward(id_rt, regfile_rt_value, mem.write_register, mem.execute_result);
    id_rs_operand <= load_delay_value when ex.valid = '0' and load_delay_valid = '1'
                                           and matches(id_rs, load_delay_register) = '1' else
                     id_rs_value;
    id_rt_operand <= load_delay_value when ex.valid = '0' and load_delay_valid = '1'
                                           and matches(id_rt, load_delay_register) = '1' else
                     id_rt_value;

    ex_result_delayed <= PROFILE = PROFILE_PLAYSTATION
                         and (ex.result_source = RESULT_MEMORY or ex.result_source = RESULT_COP0
                              or ex.result_source = RESULT_COP2);
    id_load_delay_register <= ex.write_register when ex.valid = '1' and ex_result_delayed else
                              "00000" when ex.valid = '1' else
                              load_delay_register when load_delay_valid = '1' else
                              "00000";
    id_is_unaligned_load <= '1' when id_memory_operation = MEMORY_LWL or id_memory_operation = MEMORY_LWR else '0';
    id_merges_pending_load <= id_is_unaligned_load = '1' and ex.write_register /= "00000" and ex.write_register = id_rt;

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' then
                load_delay_valid <= '0';
            elsif not pipeline_hold and ex.valid = '1' then
                if ex_commits = '1' and ex_result_delayed and ex.write_register /= "00000" then
                    load_delay_valid <= '1';
                    load_delay_register <= ex.write_register;
                    load_delay_value <= ex_rt_current_value;
                else
                    load_delay_valid <= '0';
                end if;
            end if;
        end if;
    end process;

    id_is_control_transfer <= '1' when id_branch_condition /= BRANCH_NONE or id_jump_kind /= JUMP_NONE else '0';
    id_needs_operands_now <= id_branch_condition /= BRANCH_NONE or id_jump_kind = JUMP_REGISTER;
    id_uses_hi_lo <= id_muldiv_operation /= MULDIV_NONE
                     or id_result_source = RESULT_HI or id_result_source = RESULT_LO;
    id_reads_register_written_by_execute <= ex.write_register /= "00000"
                                            and ((id_reads_rs = '1' and ex.write_register = id_rs)
                                                 or (id_reads_rt = '1' and ex.write_register = id_rt));
    id_reads_cop2 <= id_cop2_operation = COP2_READ or id_cop2_operation = COP2_STORE
                     or id_cop2_operation = COP2_ISSUE_COMMAND;
    id_accesses_cop2 <= id_reads_cop2 or id_cop2_operation = COP2_WRITE;
    id_reads_load_in_memory <= mem_is_load and mem.write_register /= "00000"
                               and ((id_reads_rs = '1' and mem.write_register = id_rs)
                                    or (id_reads_rt = '1' and mem.write_register = id_rt));
    id_stall <= instruction_translation_pending = '1' or instruction_available = '0' or (id_valid = '1' and (
                    (id_reads_register_written_by_execute and ex_result_delayed and id_merges_pending_load)
                    or (id_reads_register_written_by_execute and not ex_result_delayed
                        and (id_needs_operands_now or is_load(ex.memory_operation)))
                    or (id_needs_operands_now and id_reads_load_in_memory)
                    or (id_uses_hi_lo and (muldiv_busy = '1' or ex.muldiv_operation /= MULDIV_NONE))
                    or (id_reads_cop2 and (cop2_busy = '1' or ex.cop2_operation = COP2_ISSUE_COMMAND))
                    or (id_accesses_cop2 and ex.cop2_operation = COP2_LOAD)));

    process(all)
    begin
        case id_branch_condition is
            when BRANCH_EQ => id_branch_taken <= id_rs_operand = id_rt_operand;
            when BRANCH_NE => id_branch_taken <= id_rs_operand /= id_rt_operand;
            when BRANCH_LEZ => id_branch_taken <= signed(id_rs_operand) <= 0;
            when BRANCH_GTZ => id_branch_taken <= signed(id_rs_operand) > 0;
            when BRANCH_LTZ => id_branch_taken <= id_rs_operand(31) = '1';
            when BRANCH_GEZ => id_branch_taken <= id_rs_operand(31) = '0';
            when BRANCH_COPROCESSOR => id_branch_taken <= id_instruction(16) = '0';
            when others => id_branch_taken <= false;
        end case;
    end process;

    id_pc_plus_4 <= std_ulogic_vector(unsigned(id_pc) + 4);
    id_target <= id_rs_operand when id_jump_kind = JUMP_REGISTER else
                 id_pc_plus_4(31 downto 28) & id_instruction(25 downto 0) & "00" when id_jump_kind = JUMP_IMMEDIATE else
                 std_ulogic_vector(unsigned(id_pc_plus_4) + unsigned(id_immediate(29 downto 0) & "00"));

    id_redirect <= id_valid = '1' and not id_stall and (id_jump_kind /= JUMP_NONE or id_branch_taken);

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' then
                ex <= EXECUTE_BUBBLE;
            elsif not pipeline_hold then
                ex <= (
                    valid => '1',
                    pc => id_pc,
                    write_register => id_write_register,
                    rs_value => id_rs_value,
                    rt_value => id_rt_value,
                    rs_from_memory => matches(id_rs, ex.write_register),
                    rt_from_memory => matches(id_rt, ex.write_register),
                    rs_from_writeback => matches(id_rs, mem.write_register),
                    rt_from_writeback => matches(id_rt, mem.write_register),
                    rs_from_load_delay => matches(id_rs, id_load_delay_register),
                    rt_from_load_delay => matches(id_rt, id_load_delay_register) and not id_is_unaligned_load,
                    immediate => id_immediate,
                    shift_amount => id_shift_amount,
                    alu_control => id_alu_control,
                    operand_b_is_immediate => id_operand_b_is_immediate,
                    shift_amount_from_rs => id_shift_amount_from_rs,
                    result_source => id_result_source,
                    memory_operation => id_memory_operation,
                    muldiv_operation => id_muldiv_operation,
                    in_delay_slot => id_in_delay_slot,
                    delay_slot_branch_taken => id_delay_slot_branch_taken,
                    delay_slot_branch_target => id_delay_slot_branch_target,
                    fetch_tlb_exception => id_fetch_tlb_exception,
                    fetch_tlb_refill => id_fetch_tlb_refill,
                    fetch_tlb_multiple_match => id_fetch_tlb_multiple_match,
                    fetch_bus_error => id_fetch_bus_error,
                    trap_on_overflow => id_trap_on_overflow,
                    exception_kind => id_exception_kind,
                    cop0_operation => id_cop0_operation,
                    cop0_register => id_cop0_register,
                    coprocessor_number => id_coprocessor_number,
                    cop2_operation => id_cop2_operation,
                    cop2_register => id_cop2_register,
                    cop2_command => id_instruction(24 downto 0)
                );
                if id_valid = '0' or id_stall or ex_exception then
                    ex.valid <= '0';
                    ex.write_register <= "00000";
                    ex.muldiv_operation <= MULDIV_NONE;
                    ex.cop2_operation <= COP2_NONE;
                end if;
            end if;
        end if;
    end process;

    ex_rs_value <= load_delay_value when ex.rs_from_load_delay = '1' else
                   mem.execute_result when ex.rs_from_memory = '1' else
                   wb.write_data when ex.rs_from_writeback = '1' else
                   ex.rs_value;
    ex_rt_value <= load_delay_value when ex.rt_from_load_delay = '1' else
                   mem.execute_result when ex.rt_from_memory = '1' else
                   wb.write_data when ex.rt_from_writeback = '1' else
                   ex.rt_value;
    ex_rt_current_value <= mem_result when ex.rt_from_memory = '1' else
                           wb.write_data when ex.rt_from_writeback = '1' else
                           ex.rt_value;
    ex_operand_b <= ex.immediate when ex.operand_b_is_immediate = '1' else ex_rt_value;
    ex_shift_control <= ex_rs_value(4 downto 0) when ex.shift_amount_from_rs = '1' else ex.shift_amount;

    ex_data_address <= std_ulogic_vector(unsigned(ex_rs_value) + unsigned(ex.immediate));

    u_alu: entity work.mips_alu
        port map(
            alu_control => ex.alu_control,
            shift_control => ex_shift_control,
            operand_a => ex_rs_value,
            operand_b => ex_operand_b,
            result => ex_alu_result,
            zero => open,
            overflow => ex_alu_overflow
        );

    u_store: entity work.mips_load_store
        generic map(BIG_ENDIAN => BIG_ENDIAN)
        port map(
            memory_operation => ex.memory_operation,
            byte_offset => ex_data_address(1 downto 0),
            register_value => ex_store_value,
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

    ex_fetch_address_error <= ex.pc(1 downto 0) /= "00" or (kernel_mode = '0' and ex.pc(31) = '1');
    ex_data_address_error <= ex.memory_operation /= MEMORY_NONE
                             and (ex_address_error = '1' or (kernel_mode = '0' and ex_data_address(31) = '1'));

    data_lookup_page <= ex_data_address(31 downto 12);
    ex_is_store <= ex.memory_operation /= MEMORY_NONE and not is_load(ex.memory_operation);
    ex_data_mapped <= is_mapped(ex_data_address);
    ex_data_tlb_modification <= ex_is_store and data_lookup_entry_low(10) = '0';
    ex_data_tlb_exception <= ex.memory_operation /= MEMORY_NONE and ex_data_mapped
                             and (data_lookup_hit = '0' or data_lookup_entry_low(9) = '0' or ex_data_tlb_modification);

    process(all)
    begin
        ex_exception <= ex.valid = '1';
        ex_early_exception <= ex.valid = '1';
        ex_exception_coprocessor <= "00";
        ex_exception_refill <= false;
        ex_exception_debug_vector <= false;
        ex_exception_instruction_address <= ex.pc;
        ex_exception_in_delay_slot <= ex.in_delay_slot;
        ex_exception_branch_taken <= ex.delay_slot_branch_taken;
        ex_exception_branch_target <= ex.delay_slot_branch_target;
        ex_exception_tlb_multiple_match <= '0';
        ex_bad_virtual_address_valid <= '0';
        ex_bad_virtual_address <= ex_data_address;
        if mem_bus_error then
            ex_exception <= true;
            ex_exception_code <= EXCEPTION_CODE_DATA_BUS_ERROR;
            ex_exception_instruction_address <= mem.pc;
            ex_exception_in_delay_slot <= mem.in_delay_slot;
            ex_exception_branch_taken <= mem.delay_slot_branch_taken;
            ex_exception_branch_target <= mem.delay_slot_branch_target;
        elsif interrupt_requested = '1' then
            ex_exception_code <= EXCEPTION_CODE_INTERRUPT;
        elsif instruction_breakpoint_trap = '1' then
            ex_exception_code <= EXCEPTION_CODE_BREAKPOINT;
            ex_exception_debug_vector <= true;
        elsif ex_fetch_address_error then
            ex_exception_code <= EXCEPTION_CODE_ADDRESS_ERROR_LOAD;
            ex_bad_virtual_address_valid <= '1';
            ex_bad_virtual_address <= ex.pc;
        elsif ex.fetch_tlb_exception = '1' then
            ex_exception_code <= EXCEPTION_CODE_TLB_LOAD;
            ex_exception_refill <= ex.fetch_tlb_refill = '1';
            ex_exception_tlb_multiple_match <= ex.fetch_tlb_multiple_match;
            ex_bad_virtual_address_valid <= '1';
            ex_bad_virtual_address <= ex.pc;
        elsif ex.fetch_bus_error = '1' then
            ex_exception_code <= EXCEPTION_CODE_INSTRUCTION_BUS_ERROR;
        elsif ex.exception_kind = EXCEPTION_SYSCALL then
            ex_exception_code <= EXCEPTION_CODE_SYSCALL;
        elsif ex.exception_kind = EXCEPTION_BREAK then
            ex_exception_code <= EXCEPTION_CODE_BREAKPOINT;
        elsif ex.exception_kind = EXCEPTION_RESERVED_INSTRUCTION then
            ex_exception_code <= EXCEPTION_CODE_RESERVED_INSTRUCTION;
        elsif ex.exception_kind = EXCEPTION_COPROCESSOR_UNUSABLE then
            ex_exception_code <= EXCEPTION_CODE_COPROCESSOR_UNUSABLE;
            ex_exception_coprocessor <= ex.coprocessor_number;
        elsif ex.cop0_operation /= COP0_NONE and cop0_usable = '0' then
            ex_exception_code <= EXCEPTION_CODE_COPROCESSOR_UNUSABLE;
        elsif ex.cop2_operation /= COP2_NONE and cop2_usable = '0' then
            ex_exception_code <= EXCEPTION_CODE_COPROCESSOR_UNUSABLE;
            ex_exception_coprocessor <= ex.coprocessor_number;
        elsif ex.trap_on_overflow = '1' and ex_alu_overflow = '1' then
            ex_early_exception <= false;
            ex_exception_code <= EXCEPTION_CODE_OVERFLOW;
        elsif data_breakpoint_trap = '1' then
            ex_early_exception <= false;
            ex_exception_code <= EXCEPTION_CODE_BREAKPOINT;
            ex_exception_debug_vector <= true;
        elsif ex_data_address_error then
            ex_early_exception <= false;
            if is_load(ex.memory_operation) then
                ex_exception_code <= EXCEPTION_CODE_ADDRESS_ERROR_LOAD;
            else
                ex_exception_code <= EXCEPTION_CODE_ADDRESS_ERROR_STORE;
            end if;
            ex_bad_virtual_address_valid <= '1';
        elsif ex_data_tlb_exception then
            ex_early_exception <= false;
            ex_exception_tlb_multiple_match <= data_lookup_multiple_match;
            if data_lookup_hit = '0' then
                ex_exception_refill <= ex_data_address(31) = '0';
            end if;
            if data_lookup_hit = '1' and data_lookup_entry_low(9) = '1' then
                ex_exception_code <= EXCEPTION_CODE_TLB_MODIFICATION;
            elsif ex_is_store then
                ex_exception_code <= EXCEPTION_CODE_TLB_STORE;
            else
                ex_exception_code <= EXCEPTION_CODE_TLB_LOAD;
            end if;
            ex_bad_virtual_address_valid <= '1';
        else
            ex_exception <= false;
            ex_early_exception <= false;
            ex_exception_code <= EXCEPTION_CODE_INTERRUPT;
        end if;
    end process;

    ex_commits <= '1' when ex.valid = '1' and not ex_exception and not pipeline_hold else '0';
    ex_early_commits <= '1' when ex.valid = '1' and not ex_early_exception and not pipeline_hold else '0';
    ex_exception_taken <= '1' when ex_exception and not pipeline_hold else '0';
    ex_exception_program_counter <= std_ulogic_vector(unsigned(ex_exception_instruction_address) - 4)
                                        when ex_exception_in_delay_slot = '1' else
                                    ex_exception_instruction_address;
    exception_vector <= BOOT_DEBUG_EXCEPTION_VECTOR when ex_exception_debug_vector and boot_exception_vectors = '1' else
                        DEBUG_EXCEPTION_VECTOR when ex_exception_debug_vector else
                        BOOT_USER_TLB_MISS_VECTOR when ex_exception_refill and boot_exception_vectors = '1' else
                        USER_TLB_MISS_VECTOR when ex_exception_refill else
                        BOOT_EXCEPTION_VECTOR when boot_exception_vectors = '1' else
                        GENERAL_EXCEPTION_VECTOR;

    breakpoint_data_read <= '1' when ex.valid = '1' and is_load(ex.memory_operation) else '0';
    breakpoint_data_write <= '1' when ex.valid = '1' and ex_is_store else '0';
    breakpoint_record <= '1' when ex_commits = '1' or (ex_exception_taken = '1' and ex_exception_debug_vector) else '0';

    u_cop0: entity work.mips_cop0
        generic map(PROFILE => PROFILE)
        port map(
            clk => clk,
            reset => reset,
            cop0_operation => ex.cop0_operation,
            operation_enable => ex_early_commits,
            register_address => ex.cop0_register,
            write_data => ex_rt_value,
            read_data => cop0_read_data,
            exception_taken => ex_exception_taken,
            exception_code => ex_exception_code,
            exception_in_delay_slot => ex_exception_in_delay_slot,
            exception_branch_taken => ex_exception_branch_taken,
            exception_branch_target => ex_exception_branch_target,
            exception_coprocessor => ex_exception_coprocessor,
            exception_program_counter => ex_exception_program_counter,
            exception_tlb_multiple_match => ex_exception_tlb_multiple_match,
            bad_virtual_address_valid => ex_bad_virtual_address_valid,
            bad_virtual_address => ex_bad_virtual_address,
            breakpoint_instruction_address => ex.pc,
            breakpoint_data_address => ex_data_address,
            breakpoint_data_read => breakpoint_data_read,
            breakpoint_data_write => breakpoint_data_write,
            breakpoint_record => breakpoint_record,
            instruction_breakpoint_trap => instruction_breakpoint_trap,
            data_breakpoint_trap => data_breakpoint_trap,
            hardware_interrupts => hardware_interrupts,
            interrupt_requested => interrupt_requested,
            isolated_load => ex_isolated_load,
            cache_isolated => cache_isolated,
            tlb_shutdown => tlb_shutdown,
            kernel_mode => kernel_mode,
            cop0_usable => cop0_usable,
            cop2_usable => cop2_usable,
            boot_exception_vectors => boot_exception_vectors,
            entry_high => entry_high,
            entry_low => entry_low,
            process_id_write_enable => process_id_write_enable,
            tlb_index => tlb_index,
            tlb_write_enable => tlb_write_enable,
            tlb_write_index => tlb_write_index,
            tlb_read_entry_high => tlb_read_entry_high,
            tlb_read_entry_low => tlb_read_entry_low,
            probe_hit => probe_hit,
            probe_multiple_match => probe_multiple_match,
            probe_index => probe_index
        );

    tlb_present: if HAS_TLB generate
        u_micro_tlb: entity work.mips_micro_tlb
            port map(
                clk => clk,
                flush => micro_tlb_flush,
                tlb_shutdown => tlb_shutdown,
                lookup_page => fetch_address(31 downto 12),
                lookup_hit => micro_tlb_hit,
                lookup_frame => micro_tlb_frame,
                lookup_noncacheable => micro_tlb_noncacheable,
                fill_enable => micro_tlb_fill_enable,
                fill_page => instruction_lookup_page,
                fill_frame => instruction_lookup_entry_low(31 downto 12),
                fill_noncacheable => instruction_lookup_entry_low(11)
            );

        u_tlb: entity work.mips_tlb
            port map(
                clk => clk,
                tlb_shutdown => tlb_shutdown,
                tlb_write_enable => tlb_write_enable,
                tlb_write_index => tlb_write_index,
                entry_high => entry_high,
                entry_low => entry_low,
                tlb_index => tlb_index,
                tlb_read_entry_high => tlb_read_entry_high,
                tlb_read_entry_low => tlb_read_entry_low,
                probe_hit => probe_hit,
                probe_multiple_match => probe_multiple_match,
                probe_index => probe_index,
                instruction_lookup_page => instruction_lookup_page,
                instruction_lookup_hit => instruction_lookup_hit,
                instruction_lookup_multiple_match => instruction_lookup_multiple_match,
                instruction_lookup_entry_low => instruction_lookup_entry_low,
                data_lookup_page => data_lookup_page,
                data_lookup_hit => data_lookup_hit,
                data_lookup_multiple_match => data_lookup_multiple_match,
                data_lookup_entry_low => data_lookup_entry_low
            );
    else generate
        micro_tlb_hit <= '0';
        micro_tlb_frame <= (others => '0');
        micro_tlb_noncacheable <= '0';
        tlb_read_entry_high <= (others => '0');
        tlb_read_entry_low <= (others => '0');
        probe_hit <= '0';
        probe_multiple_match <= '0';
        probe_index <= (others => '0');
        instruction_lookup_hit <= '0';
        instruction_lookup_multiple_match <= '0';
        instruction_lookup_entry_low <= (others => '0');
        data_lookup_hit <= '0';
        data_lookup_multiple_match <= '0';
        data_lookup_entry_low <= (others => '0');
    end generate;

    ex_starts_muldiv <= '1' when ex_early_commits = '1' and ex.muldiv_operation /= MULDIV_NONE else '0';

    with ex.result_source select ex_execute_result <=
        hi when RESULT_HI,
        lo when RESULT_LO,
        cop0_read_data when RESULT_COP0,
        cop2_read_data when RESULT_COP2,
        std_ulogic_vector(unsigned(ex.pc) + 8) when RESULT_LINK,
        ex_alu_result when others;

    ex_store_value <= cop2_read_data when ex.cop2_operation = COP2_STORE else ex_rt_value;
    ex_interrupted_command <= ex.valid = '1' and interrupt_requested = '1' and not mem_bus_error and not pipeline_hold
                              and cop2_usable = '1' and ex.fetch_bus_error = '0' and not ex_fetch_address_error;
    cop2_read_address <= ex.cop2_register;
    cop2_command <= ex.cop2_command;
    cop2_command_enable <= '1' when ex.cop2_operation = COP2_ISSUE_COMMAND and (ex_commits = '1' or ex_interrupted_command)
                           else '0';

    data_address <= translated_address(ex_data_address, data_lookup_entry_low(31 downto 12));
    data_cacheable <= cacheable(ex_data_address, data_lookup_entry_low(11));
    isolation_blocks_data_bus <= '0' when FORWARDS_ISOLATED_ACCESSES else cache_isolated;
    data_isolated <= '1' when FORWARDS_ISOLATED_ACCESSES and cache_isolated = '1' and data_request = '1' else '0';
    data_request <= '1' when ex_commits = '1' and isolation_blocks_data_bus = '0' and ex.memory_operation /= MEMORY_NONE else '0';
    data_read_enable <= '1' when ex_commits = '1' and isolation_blocks_data_bus = '0' and is_load(ex.memory_operation) else '0';
    data_byte_enable <= ex_byte_enable when ex_commits = '1' and isolation_blocks_data_bus = '0' else "0000";
    ex_isolated_load <= '1' when ex_commits = '1' and cache_isolated = '1' and is_load(ex.memory_operation) else '0';

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' then
                mem <= MEMORY_BUBBLE;
            elsif not pipeline_hold then
                mem <= (
                    valid => '1',
                    pc => ex.pc,
                    in_delay_slot => ex.in_delay_slot,
                    delay_slot_branch_taken => ex.delay_slot_branch_taken,
                    delay_slot_branch_target => ex.delay_slot_branch_target,
                    isolation_blocks_data_bus => isolation_blocks_data_bus,
                    write_register => ex.write_register,
                    execute_result => ex_execute_result,
                    rt_value => ex_rt_value,
                    memory_operation => ex.memory_operation,
                    cop2_operation => ex.cop2_operation,
                    cop2_register => ex.cop2_register
                );
                if ex_commits = '0' then
                    mem.valid <= '0';
                    mem.write_register <= "00000";
                    mem.cop2_operation <= COP2_NONE;
                end if;
            end if;
        end if;
    end process;

    mem_bus_error <= mem.valid = '1' and mem.memory_operation /= MEMORY_NONE and mem.isolation_blocks_data_bus = '0'
                     and response_bus_error = '1';
    mem_read_data <= (others => '0') when mem.isolation_blocks_data_bus = '1' else response_read_data;

    u_load: entity work.mips_load_store
        generic map(BIG_ENDIAN => BIG_ENDIAN)
        port map(
            memory_operation => mem.memory_operation,
            byte_offset => mem.execute_result(1 downto 0),
            register_value => mem.rt_value,
            bus_read_data => mem_read_data,
            bus_byte_enable => open,
            bus_write_data => open,
            load_result => mem_load_result,
            address_error => open
        );

    mem_is_load <= is_load(mem.memory_operation);
    mem_cop2_load_commits <= mem.valid = '1' and mem.cop2_operation = COP2_LOAD and not mem_bus_error
                             and not pipeline_hold;
    cop2_write_enable <= '1' when mem_cop2_load_commits
                                  or (ex_commits = '1' and ex.cop2_operation = COP2_WRITE)
                         else '0';
    cop2_write_address <= mem.cop2_register when mem.cop2_operation = COP2_LOAD else ex.cop2_register;
    cop2_write_data <= mem_load_result when mem.cop2_operation = COP2_LOAD else ex_rt_value;
    mem_result <= mem_load_result when mem_is_load else mem.execute_result;

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' then
                wb <= WRITEBACK_BUBBLE;
            elsif not pipeline_hold then
                if mem.valid = '0' or mem_bus_error then
                    wb <= WRITEBACK_BUBBLE;
                else
                    wb <= (valid => '1', write_register => mem.write_register, write_data => mem_result);
                end if;
            end if;
        end if;
    end process;

end architecture rtl;
