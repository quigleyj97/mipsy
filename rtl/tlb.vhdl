library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity mips_tlb is
    port(
        clk: in std_ulogic;
        tlb_write_enable: in std_ulogic;
        tlb_write_index: in std_ulogic_vector(5 downto 0);
        entry_high: in std_ulogic_vector(31 downto 0);
        entry_low: in std_ulogic_vector(31 downto 0);
        tlb_index: in std_ulogic_vector(5 downto 0);
        tlb_read_entry_high: out std_ulogic_vector(31 downto 0);
        tlb_read_entry_low: out std_ulogic_vector(31 downto 0);
        probe_hit: out std_ulogic;
        probe_index: out std_ulogic_vector(5 downto 0)
    );
end entity;

architecture rtl of mips_tlb is
    constant ENTRY_COUNT: positive := 64;
    constant GLOBAL_FLAG: natural := 0;

    subtype page_number_t is std_ulogic_vector(19 downto 0);
    subtype process_id_t is std_ulogic_vector(5 downto 0);
    subtype frame_and_flags_t is std_ulogic_vector(23 downto 0);

    type page_numbers_t is array (0 to ENTRY_COUNT - 1) of page_number_t;
    type process_ids_t is array (0 to ENTRY_COUNT - 1) of process_id_t;
    type frames_and_flags_t is array (0 to ENTRY_COUNT - 1) of frame_and_flags_t;

    signal virtual_page_numbers: page_numbers_t := (others => (others => '0'));
    signal process_ids: process_ids_t := (others => (others => '0'));
    signal frames_and_flags: frames_and_flags_t := (others => (others => '0'));

    signal read_position: natural range 0 to ENTRY_COUNT - 1;
    signal entry_matches_process: std_ulogic_vector(ENTRY_COUNT - 1 downto 0);
    signal entry_matches_probe: std_ulogic_vector(ENTRY_COUNT - 1 downto 0);

    alias entry_virtual_page_number is entry_high(31 downto 12);
    alias entry_process_id is entry_high(11 downto 6);
begin

    process(clk)
    begin
        if rising_edge(clk) then
            if tlb_write_enable = '1' then
                virtual_page_numbers(to_integer(unsigned(tlb_write_index))) <= entry_virtual_page_number;
                process_ids(to_integer(unsigned(tlb_write_index))) <= entry_process_id;
                frames_and_flags(to_integer(unsigned(tlb_write_index))) <= entry_low(31 downto 8);
            end if;
        end if;
    end process;

    read_position <= to_integer(unsigned(tlb_index));
    tlb_read_entry_high <= virtual_page_numbers(read_position) & process_ids(read_position) & "000000";
    tlb_read_entry_low <= frames_and_flags(read_position) & x"00";

    matching: for position in 0 to ENTRY_COUNT - 1 generate
        entry_matches_process(position) <= '1' when frames_and_flags(position)(GLOBAL_FLAG) = '1'
                                                    or process_ids(position) = entry_process_id
                                           else '0';
        entry_matches_probe(position) <= '1' when entry_matches_process(position) = '1'
                                                  and virtual_page_numbers(position) = entry_virtual_page_number
                                         else '0';
    end generate;

    probe_hit <= '1' when entry_matches_probe /= (entry_matches_probe'range => '0') else '0';

    process(all)
        variable encoded: unsigned(5 downto 0);
    begin
        encoded := (others => '0');
        for position in 0 to ENTRY_COUNT - 1 loop
            if entry_matches_probe(position) = '1' then
                encoded := encoded or to_unsigned(position, 6);
            end if;
        end loop;
        probe_index <= std_ulogic_vector(encoded);
    end process;

end architecture rtl;
