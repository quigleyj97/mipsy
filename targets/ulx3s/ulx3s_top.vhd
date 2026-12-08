-- ULX3S board wrapper: maps board pins (see data/ulx3s.lpf) onto blinky.
library ieee;
use ieee.std_logic_1164.all;

entity ulx3s_top is
  port (
    clk_25mhz  : in  std_logic;
    btn: in std_ulogic_vector(6 downto 0);
    led        : out std_logic_vector(7 downto 0);
    wifi_gpio0 : out std_logic   -- keep high so the ESP32 does not reset the board
  );
end entity ulx3s_top;

architecture rtl of ulx3s_top is
  signal rst : std_logic;
begin
  rst        <= not btn(0);
  wifi_gpio0 <= '1';

  u_blinky : entity work.blinky
    generic map (COUNTER_BITS => 26)  -- 25 MHz / 2**18 ~= 95 Hz on led(0), ~0.75 Hz on led(7)
    port map (clk => clk_25mhz, rst => rst, led => led);
end architecture rtl;
