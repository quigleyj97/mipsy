-- ALINX AX7203 board wrapper (XC7A200T-2FBG484I): maps board pins (see
-- ax7203.xdc) onto the SoC.
--
-- The board's 200 MHz differential oscillator feeds an MMCM that makes the
-- core clock. The reset key, both user keys and all five user LEDs are active
-- low, so they are inverted here. The SoC has 8 LED outputs and 7 button inputs:
-- LEDs 0-3 drive the carrier board LEDs and LED 4 drives the core board LED,
-- LEDs 5-7 are unused; KEY1 and KEY2 drive buttons 1 and 2, which the firmware
-- XORs into the LEDs.
library ieee;
use ieee.std_logic_1164.all;

library unisim;
use unisim.vcomponents.all;

entity ax7203_top is
  port (
    sys_clk_p   : in  std_logic;
    sys_clk_n   : in  std_logic;
    rst_n       : in  std_logic;
    key_n       : in  std_logic_vector(1 downto 0);
    led_n       : out std_logic_vector(3 downto 0);
    core_led_n  : out std_logic;
    uart_tx     : out std_logic;
    uart_rx     : in  std_logic
  );
end entity ax7203_top;

architecture rtl of ax7203_top is
  -- 200 MHz * 5 = 1000 MHz VCO, / 20 = 50 MHz.
  constant CLOCK_FREQUENCY : positive := 50_000_000;

  signal sys_clk            : std_logic;
  signal mmcm_feedback      : std_logic;
  signal mmcm_clk           : std_logic;
  signal clk                : std_logic;
  signal mmcm_locked        : std_logic;
  signal rst                : std_logic;
  signal reset_synchronizer : std_ulogic_vector(1 downto 0) := "11";
  signal buttons            : std_ulogic_vector(6 downto 0);
  signal leds               : std_ulogic_vector(7 downto 0);
begin
  u_clk_ibuf : IBUFDS
    port map (I => sys_clk_p, IB => sys_clk_n, O => sys_clk);

  u_mmcm : MMCME2_BASE
    generic map (
      CLKIN1_PERIOD    => 5.0,
      DIVCLK_DIVIDE    => 1,
      CLKFBOUT_MULT_F  => 5.0,
      CLKOUT0_DIVIDE_F => 20.0
    )
    port map (
      CLKIN1   => sys_clk,
      CLKFBIN  => mmcm_feedback,
      CLKFBOUT => mmcm_feedback,
      CLKOUT0  => mmcm_clk,
      LOCKED   => mmcm_locked,
      PWRDWN   => '0',
      RST      => '0'
    );

  u_clk_bufg : BUFG
    port map (I => mmcm_clk, O => clk);

  -- Hold the SoC in reset while the key is pressed or the MMCM is unlocked.
  rst <= (not rst_n) or (not mmcm_locked);

  process (clk)
  begin
    if rising_edge(clk) then
      reset_synchronizer <= reset_synchronizer(0) & rst;
    end if;
  end process;

  buttons <= (2 => not key_n(1), 1 => not key_n(0), others => '0');

  u_soc : entity work.mips_soc
    generic map (CLOCK_FREQUENCY => CLOCK_FREQUENCY)
    port map (
      clk => clk,
      reset => reset_synchronizer(1),
      buttons => buttons,
      leds => leds,
      uart_transmit => uart_tx,
      uart_receive => uart_rx
    );

  led_n      <= not leds(3 downto 0);
  core_led_n <= not leds(4);
end architecture rtl;
