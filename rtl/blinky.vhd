-- Free-running counter whose top 8 bits drive the LEDs.
library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity blinky is
  generic (
    -- Width of the counter. The LEDs show its 8 most significant bits, so the
    -- LSB LED toggles every 2**(COUNTER_BITS - 8) clock cycles.
    COUNTER_BITS : positive := 26
  );
  port (
    clk : in  std_logic;
    rst : in  std_logic;  -- synchronous, active high
    led : out std_logic_vector(7 downto 0)
  );
end entity blinky;

architecture rtl of blinky is
  signal counter : unsigned(COUNTER_BITS - 1 downto 0) := (others => '0');
begin
  assert COUNTER_BITS >= 8
    report "blinky: COUNTER_BITS must be at least 8" severity failure;

  process (clk)
  begin
    if rising_edge(clk) then
      if rst = '1' then
        counter <= (others => '0');
      else
        counter <= counter + 1;
      end if;
    end if;
  end process;

  led <= std_logic_vector(counter(COUNTER_BITS - 1 downto COUNTER_BITS - 8));
end architecture rtl;
