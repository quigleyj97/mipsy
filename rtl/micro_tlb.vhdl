library ieee;
use ieee.std_logic_1164.all;

entity mips_micro_tlb is
    port(
        clk: in std_ulogic;
        flush: in std_ulogic;
        tlb_shutdown: in std_ulogic;
        lookup_page: in std_ulogic_vector(19 downto 0);
        lookup_hit: out std_ulogic;
        lookup_frame: out std_ulogic_vector(19 downto 0);
        lookup_noncacheable: out std_ulogic;
        fill_enable: in std_ulogic;
        fill_page: in std_ulogic_vector(19 downto 0);
        fill_frame: in std_ulogic_vector(19 downto 0);
        fill_noncacheable: in std_ulogic := '0'
    );
end entity;

architecture rtl of mips_micro_tlb is
    type page_numbers_t is array (0 to 1) of std_ulogic_vector(19 downto 0);

    signal entry_valid: std_ulogic_vector(0 to 1) := "00";
    signal virtual_page_numbers: page_numbers_t := (others => (others => '0'));
    signal page_frame_numbers: page_numbers_t := (others => (others => '0'));
    signal noncacheable_pages: std_ulogic_vector(0 to 1) := "00";
    signal entry_matches: std_ulogic_vector(0 to 1);
    signal least_recently_used: natural range 0 to 1 := 0;
begin

    matching: for position in 0 to 1 generate
        entry_matches(position) <= '1' when entry_valid(position) = '1'
                                            and virtual_page_numbers(position) = lookup_page
                                   else '0';
    end generate;

    lookup_hit <= (entry_matches(0) or entry_matches(1)) and not tlb_shutdown;
    lookup_frame <= page_frame_numbers(0) when entry_matches(0) = '1' else page_frame_numbers(1);
    lookup_noncacheable <= noncacheable_pages(0) when entry_matches(0) = '1' else noncacheable_pages(1);

    process(clk)
    begin
        if rising_edge(clk) then
            if flush = '1' then
                entry_valid <= "00";
            elsif fill_enable = '1' then
                entry_valid(least_recently_used) <= '1';
                virtual_page_numbers(least_recently_used) <= fill_page;
                page_frame_numbers(least_recently_used) <= fill_frame;
                noncacheable_pages(least_recently_used) <= fill_noncacheable;
                least_recently_used <= 1 - least_recently_used;
            elsif entry_matches(0) = '1' then
                least_recently_used <= 1;
            elsif entry_matches(1) = '1' then
                least_recently_used <= 0;
            end if;
        end if;
    end process;

end architecture rtl;
