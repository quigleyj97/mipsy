library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_cop0 is
    generic(
        PROFILE: processor_profile_t := PROFILE_R2000
    );
    port(
        clk: in std_ulogic;
        reset: in std_ulogic;
        cop0_operation: in cop0_operation_t;
        operation_enable: in std_ulogic;
        register_address: in cop0_register_t;
        write_data: in std_ulogic_vector(31 downto 0);
        read_data: out std_ulogic_vector(31 downto 0);
        exception_taken: in std_ulogic;
        exception_code: in exception_code_t;
        exception_in_delay_slot: in std_ulogic;
        exception_branch_taken: in std_ulogic;
        exception_branch_target: in std_ulogic_vector(31 downto 0);
        exception_coprocessor: in std_ulogic_vector(1 downto 0);
        exception_program_counter: in std_ulogic_vector(31 downto 0);
        exception_tlb_multiple_match: in std_ulogic;
        bad_virtual_address_valid: in std_ulogic;
        bad_virtual_address: in std_ulogic_vector(31 downto 0);
        breakpoint_instruction_address: in std_ulogic_vector(31 downto 0);
        breakpoint_data_address: in std_ulogic_vector(31 downto 0);
        breakpoint_data_read: in std_ulogic;
        breakpoint_data_write: in std_ulogic;
        breakpoint_record: in std_ulogic;
        instruction_breakpoint_trap: out std_ulogic;
        data_breakpoint_trap: out std_ulogic;
        hardware_interrupts: in std_ulogic_vector(5 downto 0);
        interrupt_requested: out std_ulogic;
        isolated_load: in std_ulogic;
        cache_isolated: out std_ulogic;
        tlb_shutdown: out std_ulogic;
        kernel_mode: out std_ulogic;
        cop0_usable: out std_ulogic;
        cop2_usable: out std_ulogic;
        boot_exception_vectors: out std_ulogic;
        entry_high: out std_ulogic_vector(31 downto 0);
        entry_low: out std_ulogic_vector(31 downto 0);
        process_id_write_enable: out std_ulogic;
        tlb_index: out std_ulogic_vector(5 downto 0);
        tlb_write_enable: out std_ulogic;
        tlb_write_index: out std_ulogic_vector(5 downto 0);
        tlb_read_entry_high: in std_ulogic_vector(31 downto 0);
        tlb_read_entry_low: in std_ulogic_vector(31 downto 0);
        probe_hit: in std_ulogic;
        probe_multiple_match: in std_ulogic;
        probe_index: in std_ulogic_vector(5 downto 0)
    );
end entity;

architecture rtl of mips_cop0 is
    constant HAS_TLB: boolean := PROFILE = PROFILE_R2000;
    constant HAS_BRANCH_TARGET: boolean := PROFILE = PROFILE_PLAYSTATION;
    constant HAS_DEBUG_REGISTERS: boolean := PROFILE = PROFILE_PLAYSTATION;
    constant DEBUG_CONTROL_WRITABLE_BITS: std_ulogic_vector(31 downto 0) := x"FF80303F";
    constant DEBUG_ANY_BREAK: natural := 0;
    constant DEBUG_PROGRAM_COUNTER_BREAK: natural := 1;
    constant DEBUG_DATA_ADDRESS_BREAK: natural := 2;
    constant DEBUG_DATA_READ_BREAK: natural := 3;
    constant DEBUG_DATA_WRITE_BREAK: natural := 4;
    constant DEBUG_ENABLE: natural := 23;
    constant DEBUG_PROGRAM_COUNTER_ENABLE: natural := 24;
    constant DEBUG_DATA_ADDRESS_ENABLE: natural := 25;
    constant DEBUG_DATA_READ_ENABLE: natural := 26;
    constant DEBUG_DATA_WRITE_ENABLE: natural := 27;
    constant DEBUG_KERNEL_ENABLE: natural := 29;
    constant DEBUG_USER_ENABLE: natural := 30;
    constant DEBUG_TRAP_ENABLE: natural := 31;
    constant STATUS_WRITABLE_BITS: std_ulogic_vector(31 downto 0) := x"F04FFF3F";
    constant STATUS_AT_RESET: std_ulogic_vector(31 downto 0) := x"00400000";
    constant STATUS_CACHE_ISOLATED: natural := 16;
    constant STATUS_CACHE_MISS: natural := 19;
    constant STATUS_TLB_SHUTDOWN: natural := 21;
    constant ENTRY_HIGH_WRITABLE_BITS: std_ulogic_vector(31 downto 0) := x"FFFFFFC0";
    constant ENTRY_LOW_WRITABLE_BITS: std_ulogic_vector(31 downto 0) := x"FFFFFF00";
    constant FIRST_RANDOM_INDEX: unsigned(5 downto 0) := to_unsigned(63, 6);
    constant LAST_RANDOM_INDEX: unsigned(5 downto 0) := to_unsigned(8, 6);

    signal status_register: std_ulogic_vector(31 downto 0);
    signal software_interrupts: std_ulogic_vector(1 downto 0);
    signal cause_exception_code: exception_code_t;
    signal cause_branch_delay: std_ulogic;
    signal cause_branch_taken: std_ulogic;
    signal target_address_register: std_ulogic_vector(31 downto 0);
    signal cause_coprocessor: std_ulogic_vector(1 downto 0);
    signal exception_program_counter_register: std_ulogic_vector(31 downto 0);
    signal bad_virtual_address_register: std_ulogic_vector(31 downto 0);
    signal pending_interrupts: std_ulogic_vector(7 downto 0);
    signal cause_register: std_ulogic_vector(31 downto 0);
    signal index_register: std_ulogic_vector(5 downto 0);
    signal probe_failure: std_ulogic;
    signal random_index: unsigned(5 downto 0);
    signal entry_high_register: std_ulogic_vector(31 downto 0);
    signal entry_low_register: std_ulogic_vector(31 downto 0);
    signal page_table_base: std_ulogic_vector(10 downto 0);
    signal bad_virtual_page_number: std_ulogic_vector(18 downto 0);
    signal breakpoint_program_counter_register: std_ulogic_vector(31 downto 0);
    signal breakpoint_program_counter_mask_register: std_ulogic_vector(31 downto 0);
    signal breakpoint_data_address_register: std_ulogic_vector(31 downto 0);
    signal breakpoint_data_address_mask_register: std_ulogic_vector(31 downto 0);
    signal debug_control_register: std_ulogic_vector(31 downto 0);
    signal instruction_breakpoint_match: std_ulogic;
    signal data_read_breakpoint_match: std_ulogic;
    signal data_write_breakpoint_match: std_ulogic;

    function profile_processor_id return std_ulogic_vector is
    begin
        if PROFILE = PROFILE_PLAYSTATION then
            return PLAYSTATION_PROCESSOR_ID;
        end if;
        return PROCESSOR_ID;
    end function;
begin

    pending_interrupts <= hardware_interrupts & software_interrupts;

    cause_register <= cause_branch_delay & cause_branch_taken & cause_coprocessor & x"000"
                      & pending_interrupts & '0' & cause_exception_code & "00";

    with register_address select read_data <=
        probe_failure & 17x"0" & index_register & x"00" when COP0_REGISTER_INDEX,
        18x"0" & std_ulogic_vector(random_index) & x"00" when COP0_REGISTER_RANDOM,
        entry_low_register when COP0_REGISTER_ENTRY_LOW,
        page_table_base & bad_virtual_page_number & "00" when COP0_REGISTER_CONTEXT,
        entry_high_register when COP0_REGISTER_ENTRY_HIGH,
        target_address_register when COP0_REGISTER_TARGET_ADDRESS,
        breakpoint_program_counter_register when COP0_REGISTER_BREAKPOINT_PROGRAM_COUNTER,
        breakpoint_data_address_register when COP0_REGISTER_BREAKPOINT_DATA_ADDRESS,
        debug_control_register when COP0_REGISTER_DEBUG_CONTROL,
        breakpoint_data_address_mask_register when COP0_REGISTER_BREAKPOINT_DATA_ADDRESS_MASK,
        breakpoint_program_counter_mask_register when COP0_REGISTER_BREAKPOINT_PROGRAM_COUNTER_MASK,
        bad_virtual_address_register when COP0_REGISTER_BAD_VIRTUAL_ADDRESS,
        status_register when COP0_REGISTER_STATUS,
        cause_register when COP0_REGISTER_CAUSE,
        exception_program_counter_register when COP0_REGISTER_EXCEPTION_PROGRAM_COUNTER,
        profile_processor_id when COP0_REGISTER_PROCESSOR_ID,
        (others => '0') when others;

    interrupt_requested <= '1' when status_register(0) = '1'
                                    and (pending_interrupts and status_register(15 downto 8)) /= x"00"
                           else '0';
    cache_isolated <= status_register(STATUS_CACHE_ISOLATED);
    tlb_shutdown <= status_register(STATUS_TLB_SHUTDOWN);
    kernel_mode <= not status_register(1);
    cop0_usable <= not status_register(1) or status_register(28);
    cop2_usable <= status_register(30);
    boot_exception_vectors <= status_register(22);

    entry_high <= entry_high_register;
    entry_low <= entry_low_register;
    process_id_write_enable <= '1' when operation_enable = '1'
                                        and (cop0_operation = COP0_TLBR
                                             or (cop0_operation = COP0_MTC0
                                                 and register_address = COP0_REGISTER_ENTRY_HIGH))
                               else '0';
    tlb_index <= index_register;
    tlb_write_enable <= '1' when operation_enable = '1'
                                 and (cop0_operation = COP0_TLBWI or cop0_operation = COP0_TLBWR)
                        else '0';
    tlb_write_index <= std_ulogic_vector(random_index) when cop0_operation = COP0_TLBWR else index_register;

    tlb_registers: if HAS_TLB generate
        process(clk)
        begin
            if rising_edge(clk) then
                if reset = '1' or random_index = LAST_RANDOM_INDEX then
                    random_index <= FIRST_RANDOM_INDEX;
                else
                    random_index <= random_index - 1;
                end if;
            end if;
        end process;

        process(clk)
        begin
            if rising_edge(clk) then
                if reset = '1' then
                    index_register <= (others => '0');
                    probe_failure <= '0';
                    entry_high_register <= (others => '0');
                    entry_low_register <= (others => '0');
                    page_table_base <= (others => '0');
                    bad_virtual_page_number <= (others => '0');
                elsif exception_taken = '1' then
                    if exception_code = EXCEPTION_CODE_TLB_MODIFICATION or exception_code = EXCEPTION_CODE_TLB_LOAD
                       or exception_code = EXCEPTION_CODE_TLB_STORE then
                        bad_virtual_page_number <= bad_virtual_address(30 downto 12);
                        entry_high_register(31 downto 12) <= bad_virtual_address(31 downto 12);
                    end if;
                elsif isolated_load = '0' and operation_enable = '1' then
                    case cop0_operation is
                        when COP0_MTC0 =>
                            case register_address is
                                when COP0_REGISTER_INDEX =>
                                    index_register <= write_data(13 downto 8);
                                when COP0_REGISTER_ENTRY_LOW =>
                                    entry_low_register <= write_data and ENTRY_LOW_WRITABLE_BITS;
                                when COP0_REGISTER_CONTEXT =>
                                    page_table_base <= write_data(31 downto 21);
                                when COP0_REGISTER_ENTRY_HIGH =>
                                    entry_high_register <= write_data and ENTRY_HIGH_WRITABLE_BITS;
                                when others =>
                                    null;
                            end case;
                        when COP0_TLBR =>
                            entry_high_register <= tlb_read_entry_high;
                            entry_low_register <= tlb_read_entry_low;
                        when COP0_TLBP =>
                            probe_failure <= not probe_hit;
                            if probe_hit = '1' then
                                index_register <= probe_index;
                            end if;
                        when others =>
                            null;
                    end case;
                end if;
            end if;
        end process;
    else generate
        random_index <= (others => '0');
        index_register <= (others => '0');
        probe_failure <= '0';
        entry_high_register <= (others => '0');
        entry_low_register <= (others => '0');
        page_table_base <= (others => '0');
        bad_virtual_page_number <= (others => '0');
    end generate;

    instruction_breakpoint_trap <= instruction_breakpoint_match and debug_control_register(DEBUG_TRAP_ENABLE);
    data_breakpoint_trap <= (data_read_breakpoint_match or data_write_breakpoint_match)
                            and debug_control_register(DEBUG_TRAP_ENABLE);

    debug_registers: if HAS_DEBUG_REGISTERS generate
        signal breakpoints_enabled: boolean;
        signal data_address_matches: boolean;
    begin
        breakpoints_enabled <= debug_control_register(DEBUG_ENABLE) = '1'
                               and ((status_register(1) = '0' and debug_control_register(DEBUG_KERNEL_ENABLE) = '1')
                                    or (status_register(1) = '1' and debug_control_register(DEBUG_USER_ENABLE) = '1'));
        instruction_breakpoint_match <= '1' when breakpoints_enabled
                                                 and debug_control_register(DEBUG_PROGRAM_COUNTER_ENABLE) = '1'
                                                 and ((breakpoint_instruction_address
                                                       xor breakpoint_program_counter_register)
                                                      and breakpoint_program_counter_mask_register) = x"00000000"
                                        else '0';
        data_address_matches <= breakpoints_enabled and debug_control_register(DEBUG_DATA_ADDRESS_ENABLE) = '1'
                                and ((breakpoint_data_address xor breakpoint_data_address_register)
                                     and breakpoint_data_address_mask_register) = x"00000000";
        data_read_breakpoint_match <= '1' when data_address_matches and breakpoint_data_read = '1'
                                               and debug_control_register(DEBUG_DATA_READ_ENABLE) = '1'
                                      else '0';
        data_write_breakpoint_match <= '1' when data_address_matches and breakpoint_data_write = '1'
                                                and debug_control_register(DEBUG_DATA_WRITE_ENABLE) = '1'
                                       else '0';

        process(clk)
            variable next_debug_control: std_ulogic_vector(31 downto 0);
        begin
            if rising_edge(clk) then
                if reset = '1' then
                    breakpoint_program_counter_register <= (others => '0');
                    breakpoint_program_counter_mask_register <= (others => '0');
                    breakpoint_data_address_register <= (others => '0');
                    breakpoint_data_address_mask_register <= (others => '0');
                    debug_control_register <= (others => '0');
                else
                    next_debug_control := debug_control_register;
                    if operation_enable = '1' and cop0_operation = COP0_MTC0 then
                        case register_address is
                            when COP0_REGISTER_BREAKPOINT_PROGRAM_COUNTER =>
                                breakpoint_program_counter_register <= write_data;
                            when COP0_REGISTER_BREAKPOINT_PROGRAM_COUNTER_MASK =>
                                breakpoint_program_counter_mask_register <= write_data;
                            when COP0_REGISTER_BREAKPOINT_DATA_ADDRESS =>
                                breakpoint_data_address_register <= write_data;
                            when COP0_REGISTER_BREAKPOINT_DATA_ADDRESS_MASK =>
                                breakpoint_data_address_mask_register <= write_data;
                            when COP0_REGISTER_DEBUG_CONTROL =>
                                next_debug_control := write_data and DEBUG_CONTROL_WRITABLE_BITS;
                            when others =>
                                null;
                        end case;
                    end if;
                    if breakpoint_record = '1' then
                        if instruction_breakpoint_match = '1' then
                            next_debug_control(DEBUG_ANY_BREAK) := '1';
                            next_debug_control(DEBUG_PROGRAM_COUNTER_BREAK) := '1';
                        end if;
                        if data_read_breakpoint_match = '1' and instruction_breakpoint_trap = '0' then
                            next_debug_control(DEBUG_ANY_BREAK) := '1';
                            next_debug_control(DEBUG_DATA_ADDRESS_BREAK) := '1';
                            next_debug_control(DEBUG_DATA_READ_BREAK) := '1';
                        end if;
                        if data_write_breakpoint_match = '1' and instruction_breakpoint_trap = '0' then
                            next_debug_control(DEBUG_ANY_BREAK) := '1';
                            next_debug_control(DEBUG_DATA_ADDRESS_BREAK) := '1';
                            next_debug_control(DEBUG_DATA_WRITE_BREAK) := '1';
                        end if;
                    end if;
                    debug_control_register <= next_debug_control;
                end if;
            end if;
        end process;
    else generate
        breakpoint_program_counter_register <= (others => '0');
        breakpoint_program_counter_mask_register <= (others => '0');
        breakpoint_data_address_register <= (others => '0');
        breakpoint_data_address_mask_register <= (others => '0');
        debug_control_register <= (others => '0');
        instruction_breakpoint_match <= '0';
        data_read_breakpoint_match <= '0';
        data_write_breakpoint_match <= '0';
    end generate;

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' then
                status_register <= STATUS_AT_RESET;
                software_interrupts <= "00";
                cause_exception_code <= (others => '0');
                cause_branch_delay <= '0';
                cause_branch_taken <= '0';
                target_address_register <= (others => '0');
                cause_coprocessor <= "00";
                exception_program_counter_register <= (others => '0');
                bad_virtual_address_register <= (others => '0');
            elsif exception_taken = '1' then
                status_register(5 downto 0) <= status_register(3 downto 0) & "00";
                if exception_tlb_multiple_match = '1' then
                    status_register(STATUS_TLB_SHUTDOWN) <= '1';
                end if;
                cause_exception_code <= exception_code;
                cause_branch_delay <= exception_in_delay_slot;
                if HAS_BRANCH_TARGET then
                    cause_branch_taken <= exception_in_delay_slot and exception_branch_taken;
                    if exception_in_delay_slot = '1' and exception_branch_taken = '1' then
                        target_address_register <= exception_branch_target;
                    end if;
                end if;
                cause_coprocessor <= exception_coprocessor;
                exception_program_counter_register <= exception_program_counter;
                if bad_virtual_address_valid = '1' then
                    bad_virtual_address_register <= bad_virtual_address;
                end if;
            elsif isolated_load = '1' then
                status_register(STATUS_CACHE_MISS) <= '1';
            elsif operation_enable = '1' then
                case cop0_operation is
                    when COP0_MTC0 =>
                        case register_address is
                            when COP0_REGISTER_STATUS =>
                                status_register <= write_data and STATUS_WRITABLE_BITS;
                                status_register(STATUS_TLB_SHUTDOWN) <= tlb_shutdown;
                            when COP0_REGISTER_CAUSE =>
                                software_interrupts <= write_data(9 downto 8);
                            when COP0_REGISTER_EXCEPTION_PROGRAM_COUNTER =>
                                exception_program_counter_register <= write_data;
                            when others =>
                                null;
                        end case;
                    when COP0_RFE =>
                        status_register(3 downto 0) <= status_register(5 downto 2);
                    when COP0_TLBP =>
                        if probe_multiple_match = '1' then
                            status_register(STATUS_TLB_SHUTDOWN) <= '1';
                        end if;
                    when others =>
                        null;
                end case;
            end if;
        end if;
    end process;

end architecture rtl;
