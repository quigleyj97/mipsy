library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;
use work.mipsy_firmware_pkg.all;

entity mips_soc is
    generic(
        BIG_ENDIAN: boolean := true;
        RAM_ADDRESS_BITS: positive := 12;
        CLOCK_FREQUENCY: positive := 25_000_000;
        BAUD_RATE: positive := 115_200
    );
    port(
        clk: in std_ulogic;
        reset: in std_ulogic;
        buttons: in std_ulogic_vector(6 downto 0);
        leds: out std_ulogic_vector(7 downto 0);
        uart_transmit: out std_ulogic;
        uart_receive: in std_ulogic
    );
end entity;

architecture rtl of mips_soc is
    constant RAM_WORDS: positive := 2 ** RAM_ADDRESS_BITS;
    constant IO_REGION: std_ulogic_vector(8 downto 0) := "111110000";
    constant LED_OFFSET: std_ulogic_vector(3 downto 0) := x"0";
    constant BUTTON_OFFSET: std_ulogic_vector(3 downto 0) := x"4";
    constant UART_DATA_OFFSET: std_ulogic_vector(3 downto 0) := x"8";
    constant UART_STATUS_OFFSET: std_ulogic_vector(3 downto 0) := x"C";

    type byte_lane_t is array (0 to RAM_WORDS - 1) of std_ulogic_vector(7 downto 0);

    function initial_lane(lane: natural) return byte_lane_t is
        variable contents: byte_lane_t := (others => (others => '0'));
    begin
        for index in FIRMWARE'range loop
            if index < RAM_WORDS then
                contents(index) := FIRMWARE(index)(8 * lane + 7 downto 8 * lane);
            end if;
        end loop;
        return contents;
    end function;

    signal instruction_address: std_ulogic_vector(31 downto 0);
    signal instruction_data: std_ulogic_vector(31 downto 0);
    signal data_address: std_ulogic_vector(31 downto 0);
    signal data_read_enable: std_ulogic;
    signal data_byte_enable: std_ulogic_vector(3 downto 0);
    signal data_write_data: std_ulogic_vector(31 downto 0);
    signal data_read_data: std_ulogic_vector(31 downto 0);

    signal instruction_index: natural range 0 to RAM_WORDS - 1;
    signal data_index: natural range 0 to RAM_WORDS - 1;
    signal io_selected: boolean;
    signal ram_write_enable: std_ulogic_vector(3 downto 0);
    signal ram_read_data: std_ulogic_vector(31 downto 0);
    signal io_read_data: std_ulogic_vector(31 downto 0);
    signal io_was_selected: boolean;
    signal led_register: std_ulogic_vector(7 downto 0);
    signal transmit_data: std_ulogic_vector(7 downto 0);
    signal transmit_start: std_ulogic;
    signal transmit_ready: std_ulogic;
    signal receive_data: std_ulogic_vector(7 downto 0);
    signal receive_valid: std_ulogic;
    signal receive_acknowledge: std_ulogic;
begin

    u_core: entity work.mips_core
        generic map(BIG_ENDIAN => BIG_ENDIAN)
        port map(
            clk => clk,
            reset => reset,
            instruction_address => instruction_address,
            instruction_data => instruction_data,
            data_address => data_address,
            data_read_enable => data_read_enable,
            data_byte_enable => data_byte_enable,
            data_write_data => data_write_data,
            data_read_data => data_read_data,
            hardware_interrupts => "000000"
        );

    instruction_index <= to_integer(unsigned(instruction_address(RAM_ADDRESS_BITS + 1 downto 2)));
    data_index <= to_integer(unsigned(data_address(RAM_ADDRESS_BITS + 1 downto 2)));
    io_selected <= data_address(28 downto 20) = IO_REGION;
    ram_write_enable <= "0000" when io_selected else data_byte_enable;

    lanes: for lane in 0 to 3 generate
        signal contents: byte_lane_t := initial_lane(lane);
    begin
        process(clk)
        begin
            if rising_edge(clk) then
                if ram_write_enable(lane) = '1' then
                    contents(data_index) <= data_write_data(8 * lane + 7 downto 8 * lane);
                end if;
                ram_read_data(8 * lane + 7 downto 8 * lane) <= contents(data_index);
                instruction_data(8 * lane + 7 downto 8 * lane) <= contents(instruction_index);
            end if;
        end process;
    end generate;

    process(clk)
    begin
        if rising_edge(clk) then
            io_was_selected <= io_selected;
            io_read_data <= (others => '0');
            case data_address(3 downto 0) is
                when LED_OFFSET => io_read_data(7 downto 0) <= led_register;
                when BUTTON_OFFSET => io_read_data(6 downto 0) <= buttons;
                when UART_DATA_OFFSET => io_read_data(7 downto 0) <= receive_data;
                when UART_STATUS_OFFSET => io_read_data(1 downto 0) <= receive_valid & transmit_ready;
                when others => null;
            end case;
            if reset = '1' then
                led_register <= (others => '0');
            elsif io_selected and data_address(3 downto 0) = LED_OFFSET and data_byte_enable(0) = '1' then
                led_register <= data_write_data(7 downto 0);
            end if;
        end if;
    end process;

    data_read_data <= io_read_data when io_was_selected else ram_read_data;
    leds <= led_register;

    transmit_data <= data_write_data(7 downto 0);
    transmit_start <= '1' when io_selected and data_address(3 downto 0) = UART_DATA_OFFSET
                               and data_byte_enable(0) = '1'
                      else '0';
    receive_acknowledge <= '1' when io_selected and data_address(3 downto 0) = UART_DATA_OFFSET
                                    and data_read_enable = '1'
                           else '0';

    u_uart: entity work.mips_uart
        generic map(CLOCK_FREQUENCY => CLOCK_FREQUENCY, BAUD_RATE => BAUD_RATE)
        port map(
            clk => clk,
            reset => reset,
            transmit_data => transmit_data,
            transmit_start => transmit_start,
            transmit_ready => transmit_ready,
            receive_data => receive_data,
            receive_valid => receive_valid,
            receive_acknowledge => receive_acknowledge,
            uart_transmit => uart_transmit,
            uart_receive => uart_receive
        );

end architecture rtl;
