library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_load_store is
    generic(
        BIG_ENDIAN: boolean := true
    );
    port(
        memory_operation: in mem_op_t;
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
    signal from_msb: natural range 0 to 3;
    signal high_half: boolean;
    signal byte_value: std_ulogic_vector(7 downto 0);
    signal half_value: std_ulogic_vector(15 downto 0);
begin

    from_msb <= to_integer(unsigned(byte_offset)) when BIG_ENDIAN else
                3 - to_integer(unsigned(byte_offset));
    high_half <= (byte_offset(1) = '0') = BIG_ENDIAN;

    byte_value <= bus_read_data(31 - 8 * from_msb downto 24 - 8 * from_msb);
    half_value <= bus_read_data(31 downto 16) when high_half else bus_read_data(15 downto 0);

    process(all)
        variable keep_mask: std_ulogic_vector(31 downto 0);
    begin
        bus_byte_enable <= "0000";
        bus_write_data <= register_value;
        load_result <= bus_read_data;
        address_error <= '0';
        keep_mask := (others => '0');

        case memory_operation is
            when MEM_LB =>
                load_result <= std_ulogic_vector(resize(signed(byte_value), 32));
            when MEM_LBU =>
                load_result <= std_ulogic_vector(resize(unsigned(byte_value), 32));
            when MEM_LH | MEM_LHU =>
                address_error <= byte_offset(0);
                if memory_operation = MEM_LH then
                    load_result <= std_ulogic_vector(resize(signed(half_value), 32));
                else
                    load_result <= std_ulogic_vector(resize(unsigned(half_value), 32));
                end if;
            when MEM_LW =>
                address_error <= byte_offset(1) or byte_offset(0);
            when MEM_LWL =>
                keep_mask := std_ulogic_vector(shift_right(unsigned'(x"FFFFFFFF"), 32 - 8 * from_msb));
                load_result <= std_ulogic_vector(shift_left(unsigned(bus_read_data), 8 * from_msb))
                               or (register_value and keep_mask);
            when MEM_LWR =>
                keep_mask := std_ulogic_vector(shift_left(unsigned'(x"FFFFFFFF"), 8 * (from_msb + 1)));
                load_result <= std_ulogic_vector(shift_right(unsigned(bus_read_data), 8 * (3 - from_msb)))
                               or (register_value and keep_mask);
            when MEM_SB =>
                bus_write_data <= register_value(7 downto 0) & register_value(7 downto 0)
                                & register_value(7 downto 0) & register_value(7 downto 0);
                bus_byte_enable(3 - from_msb) <= '1';
            when MEM_SH =>
                address_error <= byte_offset(0);
                bus_write_data <= register_value(15 downto 0) & register_value(15 downto 0);
                if high_half then
                    bus_byte_enable <= "1100";
                else
                    bus_byte_enable <= "0011";
                end if;
            when MEM_SW =>
                address_error <= byte_offset(1) or byte_offset(0);
                bus_byte_enable <= "1111";
            when MEM_SWL =>
                bus_write_data <= std_ulogic_vector(shift_right(unsigned(register_value), 8 * from_msb));
                bus_byte_enable <= std_ulogic_vector(shift_right(unsigned'("1111"), from_msb));
            when MEM_SWR =>
                bus_write_data <= std_ulogic_vector(shift_left(unsigned(register_value), 8 * (3 - from_msb)));
                bus_byte_enable <= std_ulogic_vector(shift_left(unsigned'("1111"), 3 - from_msb));
            when others =>
                null;
        end case;
    end process;

end architecture rtl;
