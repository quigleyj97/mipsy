library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity mips_regfile is
    port(
        clk: in std_ulogic;
        read_addr_a: in std_ulogic_vector(4 downto 0);
        read_addr_b: in std_ulogic_vector(4 downto 0);
        read_data_a: out std_ulogic_vector(31 downto 0);
        read_data_b: out std_ulogic_vector(31 downto 0);
        write_enable: in std_ulogic;
        write_addr: in std_ulogic_vector(4 downto 0);
        write_data: in std_ulogic_vector(31 downto 0)
    );
end entity;

architecture rtl of mips_regfile is
    type reg_array_t is array (0 to 31) of std_ulogic_vector(31 downto 0);
    signal regs: reg_array_t := (others => (others => '0'));

    signal writing: std_ulogic;
begin

    writing <= '1' when write_enable = '1' and write_addr /= "00000" else '0';

    process(clk)
    begin
        if rising_edge(clk) then
            if writing = '1' then
                regs(to_integer(unsigned(write_addr))) <= write_data;
            end if;
        end if;
    end process;

    read_data_a <= x"00000000" when read_addr_a = "00000" else
                   write_data when writing = '1' and write_addr = read_addr_a else
                   regs(to_integer(unsigned(read_addr_a)));

    read_data_b <= x"00000000" when read_addr_b = "00000" else
                   write_data when writing = '1' and write_addr = read_addr_b else
                   regs(to_integer(unsigned(read_addr_b)));

end architecture rtl;
