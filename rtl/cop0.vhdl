library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_cop0 is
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
        exception_coprocessor: in std_ulogic_vector(1 downto 0);
        exception_program_counter: in std_ulogic_vector(31 downto 0);
        bad_virtual_address_valid: in std_ulogic;
        bad_virtual_address: in std_ulogic_vector(31 downto 0);
        hardware_interrupts: in std_ulogic_vector(5 downto 0);
        interrupt_requested: out std_ulogic;
        kernel_mode: out std_ulogic;
        cop0_usable: out std_ulogic;
        boot_exception_vectors: out std_ulogic
    );
end entity;

architecture rtl of mips_cop0 is
    constant STATUS_WRITABLE_BITS: std_ulogic_vector(31 downto 0) := x"F040FF3F";
    constant STATUS_AT_RESET: std_ulogic_vector(31 downto 0) := x"00400000";

    signal status_register: std_ulogic_vector(31 downto 0);
    signal software_interrupts: std_ulogic_vector(1 downto 0);
    signal cause_exception_code: exception_code_t;
    signal cause_branch_delay: std_ulogic;
    signal cause_coprocessor: std_ulogic_vector(1 downto 0);
    signal exception_program_counter_register: std_ulogic_vector(31 downto 0);
    signal bad_virtual_address_register: std_ulogic_vector(31 downto 0);
    signal pending_interrupts: std_ulogic_vector(7 downto 0);
    signal cause_register: std_ulogic_vector(31 downto 0);
begin

    pending_interrupts <= hardware_interrupts & software_interrupts;

    cause_register <= cause_branch_delay & '0' & cause_coprocessor & x"000"
                      & pending_interrupts & '0' & cause_exception_code & "00";

    with register_address select read_data <=
        bad_virtual_address_register when COP0_REGISTER_BAD_VIRTUAL_ADDRESS,
        status_register when COP0_REGISTER_STATUS,
        cause_register when COP0_REGISTER_CAUSE,
        exception_program_counter_register when COP0_REGISTER_EXCEPTION_PROGRAM_COUNTER,
        PROCESSOR_ID when COP0_REGISTER_PROCESSOR_ID,
        (others => '0') when others;

    interrupt_requested <= '1' when status_register(0) = '1'
                                    and (pending_interrupts and status_register(15 downto 8)) /= x"00"
                           else '0';
    kernel_mode <= not status_register(1);
    cop0_usable <= not status_register(1) or status_register(28);
    boot_exception_vectors <= status_register(22);

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' then
                status_register <= STATUS_AT_RESET;
                software_interrupts <= "00";
                cause_exception_code <= (others => '0');
                cause_branch_delay <= '0';
                cause_coprocessor <= "00";
                exception_program_counter_register <= (others => '0');
                bad_virtual_address_register <= (others => '0');
            elsif exception_taken = '1' then
                status_register(5 downto 0) <= status_register(3 downto 0) & "00";
                cause_exception_code <= exception_code;
                cause_branch_delay <= exception_in_delay_slot;
                cause_coprocessor <= exception_coprocessor;
                exception_program_counter_register <= exception_program_counter;
                if bad_virtual_address_valid = '1' then
                    bad_virtual_address_register <= bad_virtual_address;
                end if;
            elsif operation_enable = '1' then
                case cop0_operation is
                    when COP0_MTC0 =>
                        case register_address is
                            when COP0_REGISTER_STATUS =>
                                status_register <= write_data and STATUS_WRITABLE_BITS;
                            when COP0_REGISTER_CAUSE =>
                                software_interrupts <= write_data(9 downto 8);
                            when COP0_REGISTER_EXCEPTION_PROGRAM_COUNTER =>
                                exception_program_counter_register <= write_data;
                            when others =>
                                null;
                        end case;
                    when COP0_RFE =>
                        status_register(3 downto 0) <= status_register(5 downto 2);
                    when others =>
                        null;
                end case;
            end if;
        end if;
    end process;

end architecture rtl;
