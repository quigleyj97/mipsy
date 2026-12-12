library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_load_store is
    generic(
        BIG_ENDIAN: boolean := true
    );
    port(
        memory_operation: in memory_operation_t;
        byte_offset: in std_ulogic_vector(1 downto 0);
        register_value: in std_ulogic_vector(31 downto 0);
        bus_read_data: in std_ulogic_vector(31 downto 0);
        bus_byte_enable: out std_ulogic_vector(3 downto 0);
        bus_write_data: out std_ulogic_vector(31 downto 0);
        load_result: out std_ulogic_vector(31 downto 0);
        address_error: out std_ulogic
    );
end entity;

architecture rtl of mips_load_store is
    signal bytes_from_most_significant: natural range 0 to 3;
    signal upper_halfword: boolean;
    signal loaded_byte: std_ulogic_vector(7 downto 0);
    signal loaded_halfword: std_ulogic_vector(15 downto 0);
begin

    bytes_from_most_significant <= to_integer(unsigned(byte_offset)) when BIG_ENDIAN else
                3 - to_integer(unsigned(byte_offset));
    upper_halfword <= (byte_offset(1) = '0') = BIG_ENDIAN;

    loaded_byte <= bus_read_data(31 - 8 * bytes_from_most_significant downto 24 - 8 * bytes_from_most_significant);
    loaded_halfword <= bus_read_data(31 downto 16) when upper_halfword else bus_read_data(15 downto 0);

    process(all)
        variable keep_mask: std_ulogic_vector(31 downto 0);
    begin
        bus_byte_enable <= "0000";
        bus_write_data <= register_value;
        load_result <= bus_read_data;
        address_error <= '0';
        keep_mask := (others => '0');

        case memory_operation is
            when MEMORY_LB =>
                load_result <= std_ulogic_vector(resize(signed(loaded_byte), 32));
            when MEMORY_LBU =>
                load_result <= std_ulogic_vector(resize(unsigned(loaded_byte), 32));
            when MEMORY_LH | MEMORY_LHU =>
                address_error <= byte_offset(0);
                if memory_operation = MEMORY_LH then
                    load_result <= std_ulogic_vector(resize(signed(loaded_halfword), 32));
                else
                    load_result <= std_ulogic_vector(resize(unsigned(loaded_halfword), 32));
                end if;
            when MEMORY_LW =>
                address_error <= byte_offset(1) or byte_offset(0);
            when MEMORY_LWL =>
                keep_mask := std_ulogic_vector(shift_right(unsigned'(x"FFFFFFFF"), 32 - 8 * bytes_from_most_significant));
                load_result <= std_ulogic_vector(shift_left(unsigned(bus_read_data), 8 * bytes_from_most_significant))
                               or (register_value and keep_mask);
            when MEMORY_LWR =>
                keep_mask := std_ulogic_vector(shift_left(unsigned'(x"FFFFFFFF"), 8 * (bytes_from_most_significant + 1)));
                load_result <= std_ulogic_vector(shift_right(unsigned(bus_read_data), 8 * (3 - bytes_from_most_significant)))
                               or (register_value and keep_mask);
            when MEMORY_SB =>
                bus_write_data <= register_value(7 downto 0) & register_value(7 downto 0)
                                & register_value(7 downto 0) & register_value(7 downto 0);
                bus_byte_enable(3 - bytes_from_most_significant) <= '1';
            when MEMORY_SH =>
                address_error <= byte_offset(0);
                bus_write_data <= register_value(15 downto 0) & register_value(15 downto 0);
                if upper_halfword then
                    bus_byte_enable <= "1100";
                else
                    bus_byte_enable <= "0011";
                end if;
            when MEMORY_SW =>
                address_error <= byte_offset(1) or byte_offset(0);
                bus_byte_enable <= "1111";
            when MEMORY_SWL =>
                bus_write_data <= std_ulogic_vector(shift_right(unsigned(register_value), 8 * bytes_from_most_significant));
                bus_byte_enable <= std_ulogic_vector(shift_right(unsigned'("1111"), bytes_from_most_significant));
            when MEMORY_SWR =>
                bus_write_data <= std_ulogic_vector(shift_left(unsigned(register_value), 8 * (3 - bytes_from_most_significant)));
                bus_byte_enable <= std_ulogic_vector(shift_left(unsigned'("1111"), 3 - bytes_from_most_significant));
            when others =>
                null;
        end case;
    end process;

end architecture rtl;
