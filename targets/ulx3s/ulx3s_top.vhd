-- ULX3S board wrapper: maps board pins (see data/ulx3s.lpf) onto blinky.
library ieee;
use ieee.std_logic_1164.all;

entity ulx3s_top is
  port (
    clk_25mhz  : in  std_logic;
    btn: in std_ulogic_vector(6 downto 0);
    led        : out std_logic_vector(7 downto 0);
    ftdi_rxd   : out std_logic;
    ftdi_txd   : in  std_logic;
    wifi_gpio0 : out std_logic   -- keep high so the ESP32 does not reset the board
  );
end entity ulx3s_top;

architecture rtl of ulx3s_top is
  signal rst : std_logic;
  signal reset_synchronizer : std_ulogic_vector(1 downto 0) := "11";
begin
  rst        <= not btn(0);
  wifi_gpio0 <= '1';

  process (clk_25mhz)
  begin
    if rising_edge(clk_25mhz) then
      reset_synchronizer <= reset_synchronizer(0) & rst;
    end if;
  end process;

  u_soc : entity work.mips_soc
    port map (
      clk => clk_25mhz,
      reset => reset_synchronizer(1),
      buttons => btn,
      leds => led,
      uart_transmit => ftdi_rxd,
      uart_receive => ftdi_txd
    );
end architecture rtl;
