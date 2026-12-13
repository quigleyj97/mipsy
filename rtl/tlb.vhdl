library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity mips_tlb is
    port(
        clk: in std_ulogic;
        tlb_shutdown: in std_ulogic;
        tlb_write_enable: in std_ulogic;
        tlb_write_index: in std_ulogic_vector(5 downto 0);
        entry_high: in std_ulogic_vector(31 downto 0);
        entry_low: in std_ulogic_vector(31 downto 0);
        tlb_index: in std_ulogic_vector(5 downto 0);
        tlb_read_entry_high: out std_ulogic_vector(31 downto 0);
        tlb_read_entry_low: out std_ulogic_vector(31 downto 0);
        probe_hit: out std_ulogic;
        probe_multiple_match: out std_ulogic;
        probe_index: out std_ulogic_vector(5 downto 0);
        instruction_lookup_page: in std_ulogic_vector(19 downto 0);
        instruction_lookup_hit: out std_ulogic;
        instruction_lookup_multiple_match: out std_ulogic;
        instruction_lookup_entry_low: out std_ulogic_vector(31 downto 0);
        data_lookup_page: in std_ulogic_vector(19 downto 0);
        data_lookup_hit: out std_ulogic;
        data_lookup_multiple_match: out std_ulogic;
        data_lookup_entry_low: out std_ulogic_vector(31 downto 0)
    );
end entity;

architecture rtl of mips_tlb is
    constant INDEX_BITS: positive := 6;
    constant ENTRY_COUNT: positive := 2 ** INDEX_BITS;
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
    signal entry_matches_instruction: std_ulogic_vector(ENTRY_COUNT - 1 downto 0);
    signal entry_matches_data: std_ulogic_vector(ENTRY_COUNT - 1 downto 0);

    type match_summary_t is record
        any_match: std_ulogic;
        multiple_match: std_ulogic;
        entry_low: frame_and_flags_t;
    end record;

    function summarize(matches: std_ulogic_vector; entries: frames_and_flags_t; first: natural; count: positive)
        return match_summary_t is
        variable lower: match_summary_t;
        variable upper: match_summary_t;
        variable combined: match_summary_t;
    begin
        if count = 1 then
            combined.any_match := matches(first);
            combined.multiple_match := '0';
            combined.entry_low := entries(first) and (frame_and_flags_t'range => matches(first));
            return combined;
        end if;
        lower := summarize(matches, entries, first, count / 2);
        upper := summarize(matches, entries, first + count / 2, count / 2);
        combined.any_match := lower.any_match or upper.any_match;
        combined.multiple_match := lower.multiple_match or upper.multiple_match
                                   or (lower.any_match and upper.any_match);
        combined.entry_low := lower.entry_low or upper.entry_low;
        return combined;
    end function;

    signal probe_summary: match_summary_t;
    signal instruction_summary: match_summary_t;
    signal data_summary: match_summary_t;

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
        entry_matches_instruction(position) <= '1' when entry_matches_process(position) = '1'
                                                        and virtual_page_numbers(position) = instruction_lookup_page
                                               else '0';
        entry_matches_data(position) <= '1' when entry_matches_process(position) = '1'
                                                 and virtual_page_numbers(position) = data_lookup_page
                                        else '0';
    end generate;

    probe_summary <= summarize(entry_matches_probe, frames_and_flags, 0, ENTRY_COUNT);
    instruction_summary <= summarize(entry_matches_instruction, frames_and_flags, 0, ENTRY_COUNT);
    data_summary <= summarize(entry_matches_data, frames_and_flags, 0, ENTRY_COUNT);
    probe_multiple_match <= probe_summary.multiple_match;
    probe_hit <= probe_summary.any_match and not probe_summary.multiple_match and not tlb_shutdown;
    instruction_lookup_multiple_match <= instruction_summary.multiple_match;
    instruction_lookup_hit <= instruction_summary.any_match and not instruction_summary.multiple_match
                              and not tlb_shutdown;
    instruction_lookup_entry_low <= instruction_summary.entry_low & x"00";
    data_lookup_multiple_match <= data_summary.multiple_match;
    data_lookup_hit <= data_summary.any_match and not data_summary.multiple_match and not tlb_shutdown;
    data_lookup_entry_low <= data_summary.entry_low & x"00";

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
