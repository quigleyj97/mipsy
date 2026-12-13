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

    function any_set(matches: std_ulogic_vector) return std_ulogic is
    begin
        if matches = (matches'range => '0') then
            return '0';
        end if;
        return '1';
    end function;

    function positions_with_index_bit(index_bit: natural) return std_ulogic_vector is
        variable positions: std_ulogic_vector(ENTRY_COUNT - 1 downto 0) := (others => '0');
    begin
        for position in 0 to ENTRY_COUNT - 1 loop
            if (position / 2 ** index_bit) mod 2 = 1 then
                positions(position) := '1';
            end if;
        end loop;
        return positions;
    end function;

    function multiple_set(matches: std_ulogic_vector(ENTRY_COUNT - 1 downto 0)) return std_ulogic is
        variable multiple: std_ulogic := '0';
    begin
        for index_bit in 0 to INDEX_BITS - 1 loop
            multiple := multiple or (any_set(matches and positions_with_index_bit(index_bit))
                                     and any_set(matches and not positions_with_index_bit(index_bit)));
        end loop;
        return multiple;
    end function;

    function matching_entry_low(matches: std_ulogic_vector; entries: frames_and_flags_t) return std_ulogic_vector is
        variable combined: frame_and_flags_t := (others => '0');
    begin
        for position in 0 to ENTRY_COUNT - 1 loop
            if matches(position) = '1' then
                combined := combined or entries(position);
            end if;
        end loop;
        return combined & x"00";
    end function;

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

    probe_multiple_match <= multiple_set(entry_matches_probe);
    probe_hit <= any_set(entry_matches_probe) and not probe_multiple_match and not tlb_shutdown;
    instruction_lookup_multiple_match <= multiple_set(entry_matches_instruction);
    instruction_lookup_hit <= any_set(entry_matches_instruction) and not instruction_lookup_multiple_match
                              and not tlb_shutdown;
    instruction_lookup_entry_low <= matching_entry_low(entry_matches_instruction, frames_and_flags);
    data_lookup_multiple_match <= multiple_set(entry_matches_data);
    data_lookup_hit <= any_set(entry_matches_data) and not data_lookup_multiple_match and not tlb_shutdown;
    data_lookup_entry_low <= matching_entry_low(entry_matches_data, frames_and_flags);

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
