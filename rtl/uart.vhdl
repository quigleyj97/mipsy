library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity mips_uart is
    generic(
        CLOCK_FREQUENCY: positive := 25_000_000;
        BAUD_RATE: positive := 115_200
    );
    port(
        clk: in std_ulogic;
        reset: in std_ulogic;
        transmit_data: in std_ulogic_vector(7 downto 0);
        transmit_start: in std_ulogic;
        transmit_ready: out std_ulogic;
        receive_data: out std_ulogic_vector(7 downto 0);
        receive_valid: out std_ulogic;
        receive_acknowledge: in std_ulogic;
        uart_transmit: out std_ulogic;
        uart_receive: in std_ulogic
    );
end entity;

architecture rtl of mips_uart is
    constant CYCLES_PER_BIT: positive := CLOCK_FREQUENCY / BAUD_RATE;
    constant BITS_PER_FRAME: positive := 10;

    type receive_state_t is (RECEIVE_IDLE, RECEIVE_START_BIT, RECEIVE_DATA_BITS, RECEIVE_STOP_BIT, RECEIVE_WAIT_FOR_IDLE);

    signal transmit_shift: std_ulogic_vector(BITS_PER_FRAME - 1 downto 0);
    signal transmit_bits_remaining: natural range 0 to BITS_PER_FRAME;
    signal transmit_cycle_count: natural range 0 to CYCLES_PER_BIT - 1;

    signal receive_synchronizer: std_ulogic_vector(1 downto 0) := "11";
    signal receive_line: std_ulogic;
    signal receive_state: receive_state_t;
    signal receive_cycle_count: natural range 0 to CYCLES_PER_BIT - 1;
    signal receive_bits_remaining: natural range 0 to 7;
    signal receive_shift: std_ulogic_vector(7 downto 0);
    signal received_byte: std_ulogic_vector(7 downto 0);
begin

    transmit_ready <= '1' when transmit_bits_remaining = 0 else '0';
    uart_transmit <= transmit_shift(0);

    process(clk)
    begin
        if rising_edge(clk) then
            if reset = '1' then
                transmit_shift <= (others => '1');
                transmit_bits_remaining <= 0;
                transmit_cycle_count <= 0;
            elsif transmit_bits_remaining = 0 then
                if transmit_start = '1' then
                    transmit_shift <= '1' & transmit_data & '0';
                    transmit_bits_remaining <= BITS_PER_FRAME;
                    transmit_cycle_count <= CYCLES_PER_BIT - 1;
                end if;
            elsif transmit_cycle_count = 0 then
                transmit_shift <= '1' & transmit_shift(BITS_PER_FRAME - 1 downto 1);
                transmit_bits_remaining <= transmit_bits_remaining - 1;
                transmit_cycle_count <= CYCLES_PER_BIT - 1;
            else
                transmit_cycle_count <= transmit_cycle_count - 1;
            end if;
        end if;
    end process;

    receive_line <= receive_synchronizer(1);
    receive_data <= received_byte;

    process(clk)
    begin
        if rising_edge(clk) then
            receive_synchronizer <= receive_synchronizer(0) & uart_receive;
            if reset = '1' then
                receive_state <= RECEIVE_WAIT_FOR_IDLE;
                receive_valid <= '0';
                receive_cycle_count <= 0;
                receive_bits_remaining <= 0;
                receive_shift <= (others => '0');
                received_byte <= (others => '0');
            else
                if receive_acknowledge = '1' then
                    receive_valid <= '0';
                end if;
                if receive_cycle_count /= 0 then
                    receive_cycle_count <= receive_cycle_count - 1;
                else
                    case receive_state is
                        when RECEIVE_IDLE =>
                            if receive_line = '0' then
                                receive_state <= RECEIVE_START_BIT;
                                receive_cycle_count <= CYCLES_PER_BIT / 2 - 1;
                            end if;
                        when RECEIVE_START_BIT =>
                            if receive_line = '0' then
                                receive_state <= RECEIVE_DATA_BITS;
                                receive_bits_remaining <= 7;
                                receive_cycle_count <= CYCLES_PER_BIT - 1;
                            else
                                receive_state <= RECEIVE_IDLE;
                            end if;
                        when RECEIVE_DATA_BITS =>
                            receive_shift <= receive_line & receive_shift(7 downto 1);
                            receive_cycle_count <= CYCLES_PER_BIT - 1;
                            if receive_bits_remaining = 0 then
                                receive_state <= RECEIVE_STOP_BIT;
                            else
                                receive_bits_remaining <= receive_bits_remaining - 1;
                            end if;
                        when RECEIVE_STOP_BIT =>
                            if receive_line = '1' then
                                received_byte <= receive_shift;
                                receive_valid <= '1';
                                receive_state <= RECEIVE_IDLE;
                            else
                                receive_state <= RECEIVE_WAIT_FOR_IDLE;
                            end if;
                        when RECEIVE_WAIT_FOR_IDLE =>
                            if receive_line = '1' then
                                receive_state <= RECEIVE_IDLE;
                            end if;
                    end case;
                end if;
            end if;
        end if;
    end process;

end architecture rtl;
