library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_muldiv is
    port(
        clk: in std_ulogic;
        reset: in std_ulogic;
        start: in std_ulogic;
        muldiv_operation: in muldiv_operation_t;
        rs_value: in std_ulogic_vector(31 downto 0);
        rt_value: in std_ulogic_vector(31 downto 0);
        busy: out std_ulogic;
        hi: out std_ulogic_vector(31 downto 0);
        lo: out std_ulogic_vector(31 downto 0)
    );
end entity;

architecture rtl of mips_muldiv is
    signal hi_register: std_ulogic_vector(31 downto 0) := (others => '0');
    signal lo_register: std_ulogic_vector(31 downto 0) := (others => '0');
    signal steps_remaining: natural range 0 to 32 := 0;
    signal finishing: boolean := false;
    signal dividing: boolean := false;
    signal upper_bits: unsigned(31 downto 0) := (others => '0');
    signal lower_bits: unsigned(31 downto 0) := (others => '0');
    signal operand_magnitude: unsigned(31 downto 0) := (others => '0');
    signal negate_result: boolean := false;
    signal negate_remainder: boolean := false;

    function magnitude(value: std_ulogic_vector(31 downto 0); negative: boolean) return unsigned is
    begin
        if negative then
            return unsigned(-signed(value));
        end if;
        return unsigned(value);
    end function;
begin

    process(clk)
        variable is_signed: boolean;
        variable rs_negative: boolean;
        variable rt_negative: boolean;
        variable shifted_remainder: unsigned(32 downto 0);
        variable trial_difference: unsigned(32 downto 0);
        variable partial_sum: unsigned(32 downto 0);
        variable product: unsigned(63 downto 0);
    begin
        if rising_edge(clk) then
            if reset = '1' then
                steps_remaining <= 0;
                finishing <= false;
            elsif start = '1' then
                case muldiv_operation is
                    when MULDIV_MTHI =>
                        hi_register <= rs_value;
                    when MULDIV_MTLO =>
                        lo_register <= rs_value;
                    when MULDIV_MULT | MULDIV_MULTU | MULDIV_DIV | MULDIV_DIVU =>
                        is_signed := muldiv_operation = MULDIV_MULT or muldiv_operation = MULDIV_DIV;
                        rs_negative := is_signed and rs_value(31) = '1';
                        rt_negative := is_signed and rt_value(31) = '1';
                        dividing <= muldiv_operation = MULDIV_DIV or muldiv_operation = MULDIV_DIVU;
                        upper_bits <= (others => '0');
                        lower_bits <= magnitude(rs_value, rs_negative);
                        operand_magnitude <= magnitude(rt_value, rt_negative);
                        negate_result <= rs_negative /= rt_negative;
                        negate_remainder <= rs_negative;
                        steps_remaining <= 32;
                    when others =>
                        null;
                end case;
            elsif steps_remaining > 0 then
                if dividing then
                    shifted_remainder := upper_bits & lower_bits(31);
                    trial_difference := shifted_remainder - ('0' & operand_magnitude);
                    if trial_difference(32) = '0' then
                        upper_bits <= trial_difference(31 downto 0);
                        lower_bits <= lower_bits(30 downto 0) & '1';
                    else
                        upper_bits <= shifted_remainder(31 downto 0);
                        lower_bits <= lower_bits(30 downto 0) & '0';
                    end if;
                else
                    partial_sum := '0' & upper_bits;
                    if lower_bits(0) = '1' then
                        partial_sum := partial_sum + operand_magnitude;
                    end if;
                    upper_bits <= partial_sum(32 downto 1);
                    lower_bits <= partial_sum(0) & lower_bits(31 downto 1);
                end if;
                steps_remaining <= steps_remaining - 1;
                finishing <= steps_remaining = 1;
            elsif finishing then
                if dividing then
                    if negate_result then
                        lo_register <= std_ulogic_vector(-signed(lower_bits));
                    else
                        lo_register <= std_ulogic_vector(lower_bits);
                    end if;
                    if negate_remainder then
                        hi_register <= std_ulogic_vector(-signed(upper_bits));
                    else
                        hi_register <= std_ulogic_vector(upper_bits);
                    end if;
                else
                    product := upper_bits & lower_bits;
                    if negate_result then
                        product := unsigned(-signed(product));
                    end if;
                    hi_register <= std_ulogic_vector(product(63 downto 32));
                    lo_register <= std_ulogic_vector(product(31 downto 0));
                end if;
                finishing <= false;
            end if;
        end if;
    end process;

    busy <= '1' when steps_remaining > 0 or finishing else '0';
    hi <= hi_register;
    lo <= lo_register;

end architecture rtl;
