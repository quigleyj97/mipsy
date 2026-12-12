library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

use work.mipsy_pkg.all;

entity mips_alu is
    port(
        alu_control: in alu_op_t;
        shift_control: in std_ulogic_vector(4 downto 0);
        operand_a: in std_ulogic_vector(31 downto 0);
        operand_b: in std_ulogic_vector(31 downto 0);
        result: out std_ulogic_vector(31 downto 0);
        zero: out std_ulogic;
        overflow: out std_ulogic
    );
end entity;

architecture rtl of mips_alu is
    alias a is operand_a;
    alias b is operand_b;

    signal sum: std_ulogic_vector(31 downto 0);
    signal diff: std_ulogic_vector(31 downto 0);
    signal res: std_ulogic_vector(31 downto 0);
begin

    sum <= std_ulogic_vector(unsigned(a) + unsigned(b));
    diff <= std_ulogic_vector(unsigned(a) - unsigned(b));

    process(all)
        variable n: natural range 0 to 31;
    begin
        n := to_integer(unsigned(shift_control));
        res <= (others => '0');
        overflow <= '0';

        case alu_control is
            when ALU_ADD =>
                res <= sum;
                -- Operands share a sign and the sum's sign differs from it.
                overflow <= (a(31) xnor b(31)) and (sum(31) xor a(31));
            when ALU_SUB =>
                res <= diff;
                -- Operands differ in sign and the difference's sign differs from a's.
                overflow <= (a(31) xor b(31)) and (diff(31) xor a(31));
            when ALU_AND =>
                res <= a and b;
            when ALU_OR =>
                res <= a or b;
            when ALU_XOR =>
                res <= a xor b;
            when ALU_NOR =>
                res <= a nor b;
            when ALU_SLT =>
                if signed(a) < signed(b) then
                    res(0) <= '1';
                end if;
            when ALU_SLTU =>
                if unsigned(a) < unsigned(b) then
                    res(0) <= '1';
                end if;
            when ALU_SLL =>
                res <= std_ulogic_vector(shift_left(unsigned(b), n));
            when ALU_SRL =>
                res <= std_ulogic_vector(shift_right(unsigned(b), n));
            when ALU_SRA =>
                res <= std_ulogic_vector(shift_right(signed(b), n));
            when ALU_LUI =>
                res <= b(15 downto 0) & x"0000";
            when others =>
                null;  -- unused encodings give zero
        end case;
    end process;

    result <= res;
    zero <= '1' when res = x"00000000" else '0';

end architecture rtl;
